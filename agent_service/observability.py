"""Bounded, privacy-safe per-stage telemetry for synchronous agent requests.

The trace ID is random and never doubles as an authentication or inspection token.
Only explicitly selected scalar fields are emitted; never log request/response bodies.
"""
import json
import logging
import os
import re
from contextvars import ContextVar
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from functools import wraps
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit
from uuid import uuid4

LOG = logging.getLogger('uvicorn.error')
CURRENT = ContextVar('sarela_agent_trace', default=None)
IDENTIFIER = re.compile(r'[a-zA-Z0-9_.:-]{1,100}\Z')


def identifier(value):
    return value if isinstance(value, str) and IDENTIFIER.fullmatch(value) else None


def number(value):
    return value if type(value) is int and value >= 0 else None


def total(values):
    return sum(values) if all(v is not None for v in values) else None


def domain(url):
    if not isinstance(url, str):
        return None
    try:
        host = urlsplit(url).hostname
        return host if host and len(host) <= 253 and re.fullmatch(r'[a-zA-Z0-9.-]+', host) else None
    except (TypeError, ValueError):
        return None


def release():
    value = os.getenv('SARELA_RELEASE_SHA', '')
    if not value:
        value = Path.cwd().name.removeprefix('sarela-release-')
    return value if re.fullmatch(r'[a-f0-9]{7,40}', value) else None


def emit(event, **fields):
    ctx = CURRENT.get()
    if ctx is None:
        return
    LOG.info('SARELA_TRACE %s', json.dumps({
        'timestamp': datetime.now(timezone.utc).isoformat(), 'event': event,
        'agent': ctx['agent'], 'trace_id': ctx['trace_id'],
        'request_id': ctx['request_id'], 'stage': ctx['stage'],
        'release_sha': ctx['release_sha'], **fields,
    }, separators=(',', ':'), ensure_ascii=True, allow_nan=False))


def trace_id():
    ctx = CURRENT.get()
    return ctx['trace_id'] if ctx else uuid4().hex


def correlate(previous_id):
    ctx = CURRENT.get()
    if ctx:
        ctx['trace_id'] = previous_id
        emit('agent.stage.started')


def estimate(model, inp, cached, out, web_count):
    """Optional configured estimate, not an invoice. Unknown is never treated as zero."""
    try:
        rates = json.loads(os.getenv('SARELA_MODEL_PRICES_JSON', '{}')).get(model)
        if not isinstance(rates, dict) or None in (inp, cached, out, web_count) or cached > inp:
            return None
        def rate(key):
            v = Decimal(str(rates[key]))
            if not v.is_finite() or v < 0:
                raise ValueError('invalid rate')
            return v
        amount = (Decimal(inp-cached)*rate('input_per_million') +
                  Decimal(cached)*rate('cached_input_per_million') +
                  Decimal(out)*rate('output_per_million')) / Decimal(1_000_000)
        if web_count:
            amount += Decimal(web_count)*rate('web_search_per_request')
        return str(amount.quantize(Decimal('0.00000001')))
    except (InvalidOperation, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        return None


def record_provider(kind, model, started, data=None, *, http_status=None, error=None):
    ctx = CURRENT.get()
    if ctx is None:
        return
    data = data if isinstance(data, dict) else {}
    usage = data.get('usage')
    usage = usage if isinstance(usage, dict) else {}
    def detail(key, metric):
        v = usage.get(key)
        return number(v.get(metric)) if isinstance(v, dict) else None
    inp, out, tokens = (number(usage.get(k)) for k in ('input_tokens', 'output_tokens', 'total_tokens'))
    cached = detail('input_tokens_details', 'cached_tokens')
    reasoning = detail('output_tokens_details', 'reasoning_tokens')
    tool_usage = data.get('tool_usage')
    web = tool_usage.get('web_search') if isinstance(tool_usage, dict) else None
    web_count = number(web.get('num_requests')) if isinstance(web, dict) else None
    observed = sum(1 for v in data.get('output', []) if isinstance(v, dict) and v.get('type') == 'web_search_call') if isinstance(data.get('output'), list) else None
    if kind == 'decision':
        web_count = 0  # Decision request has no tools in its payload.
    model = identifier(data.get('model')) or identifier(model)
    status = data.get('status')
    status = status if status in ('completed', 'incomplete', 'failed', 'cancelled', 'queued', 'in_progress') else None
    cost = estimate(model, inp, cached, out, web_count)
    fields = dict(operation=kind, model=model, provider_response_id=identifier(data.get('id')),
                  http_status=number(http_status), provider_status=status, error=identifier(error),
                  input_tokens=inp, cached_input_tokens=cached, output_tokens=out,
                  reasoning_tokens=reasoning, total_tokens=tokens,
                  web_search_calls_observed=observed, web_search_requests_reported=web_count,
                  cost_estimate_usd=cost, pricing_version=identifier(os.getenv('SARELA_PRICING_VERSION')),
                  elapsed_ms=round((monotonic()-started)*1000))
    ctx['calls'].append(fields)
    emit('agent.provider.call', **fields)


def traced(agent, stage):
    """Record actual provider calls, and a separate cumulative response summary."""
    def decorate(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            ctx = {'agent': agent, 'stage': stage, 'trace_id': uuid4().hex,
                   'request_id': uuid4().hex, 'release_sha': release(), 'calls': []}
            token = CURRENT.set(ctx)
            started = monotonic()
            result = None
            http_status = 200
            error = None
            try:
                if stage != 'inspect':
                    emit('agent.stage.started')
                result = fn(*args, **kwargs)
                return result
            except Exception as exc:
                http_status = getattr(exc, 'status_code', 500)
                detail = getattr(exc, 'detail', None)
                code = detail.get('code') if isinstance(detail, dict) else detail
                error = code if isinstance(code, str) and re.fullmatch(r'(?:CREDIT|LOCAL|CONFIRM)_[A-Z_]{1,80}', code) else identifier(type(exc).__name__)
                raise
            finally:
                try:
                    response = result if isinstance(result, dict) else {}
                    calls = ctx['calls']
                    costs = [c['cost_estimate_usd'] for c in calls]
                    cost = str(sum((Decimal(c) for c in costs), Decimal(0))) if all(c is not None for c in costs) else None
                    emit('agent.stage.completed', http_status=http_status, error=error,
                         status=identifier(response.get('status')), discovery_source=identifier(response.get('discovery_source')),
                         candidate_count=len(response['candidates']) if isinstance(response.get('candidates'), list) else None,
                         pages_attempted=number(response.get('pages_attempted')),
                         stage_api_requests=len(calls),
                         stage_input_tokens=total([c['input_tokens'] for c in calls]),
                         stage_output_tokens=total([c['output_tokens'] for c in calls]),
                         stage_cached_input_tokens=total([c['cached_input_tokens'] for c in calls]),
                         stage_total_tokens=total([c['total_tokens'] for c in calls]),
                         stage_cost_estimate_usd=cost,
                         response_cumulative_api_requests=number(response.get('api_requests')),
                         response_cumulative_total_tokens=number(response.get('total_tokens')),
                         elapsed_ms=round((monotonic()-started)*1000))
                finally:
                    CURRENT.reset(token)
        return wrapped
    return decorate
