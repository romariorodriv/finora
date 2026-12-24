"""Explicit optional research for additional sources; citations are not quotes."""
import os
from time import monotonic
import httpx
from ..credit.search import cited_pages
from ..observability import record_provider


def discover(currency, counter):
    key = os.getenv("OPENAI_API_KEY")
    if not key:
        raise RuntimeError("NO_PROVIDER")
    model = os.getenv("SARELA_MONEY_MODEL", "gpt-6-luna")
    started = monotonic()
    try:
        response = httpx.post("https://api.openai.com/v1/responses", headers={"Authorization": f"Bearer {key}"},
            json={"model": model, "tools": [{"type": "web_search", "search_context_size": "low"}],
                  "tool_choice": "required", "max_tool_calls": 2, "max_output_tokens": 600, "store": False,
                  "input": f"Busca hasta seis casas de cambio con páginas oficiales públicas para cambiar {currency}/{counter} en Perú. Cita páginas directas de cotización, no comparadores. No inventes tasas ni garantices que ofrecen el par. Solo fuentes públicas."},
            timeout=40, follow_redirects=False)
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict):
            raise ValueError("invalid response")
    except (httpx.HTTPError, ValueError):
        record_provider("search", model, started, error="REQUEST_OR_RESPONSE_ERROR")
        raise RuntimeError("DISCOVERY_FAILED") from None
    record_provider("search", model, started, data, http_status=200)
    if data.get("status") != "completed":
        raise RuntimeError("DISCOVERY_INCOMPLETE")
    usage = data.get("usage") or {}
    try:
        sources = cited_pages(data)[:6]
    except (TypeError, AttributeError, ValueError):
        raise RuntimeError("DISCOVERY_INVALID") from None
    return {"status": "SOURCES_FOUND" if sources else "NO_SOURCES", "sources": sources,
            "api_requests": 1, "total_tokens": usage.get("total_tokens")}
