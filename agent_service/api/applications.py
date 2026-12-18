"""One-shot, explicit application consent for reviewed integrations only.

The authorization and send-intent are committed before an external call. A
crash/timeout is an unknown outcome, not permission to repeat the submission.
"""
import asyncio
import json
import os
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field
from .jobs import JobError, job, parse_id
from ..agents.credit.application_executor import Receipt, STATUSES
from ..agents.credit.reviewed_flow import REVIEWED_CHANNELS, consent_scope, _recent
from ..agents.credit.web_consultation import PreflightBlocked, policies_from_env, reviewed_channel
from ..agents.credit.sources import provider_key, linked_form


class Approval(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: str = Field(min_length=1, max_length=120)
    scope_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    authorize: bool
    profile: dict[str, str] = Field(default_factory=dict, max_length=9)


def _blocked():
    return JobError(409, "APPLICATION_BLOCKED")


def validate_profile(profile, fields):
    if set(profile) != set(fields):
        raise _blocked()
    for key, value in profile.items():
        if not isinstance(value, str) or value != value.strip() or not 1 <= len(value) <= 254:
            raise _blocked()
        if key == "document_type" and value != "DNI":
            raise _blocked()
        if key == "dni" and not re.fullmatch(r"[0-9]{8}", value):
            raise _blocked()
        if key == "email" and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise _blocked()
        if key == "phone" and not re.fullmatch(r"\+?[0-9]{7,15}", value):
            raise _blocked()
        if key == "name" and (len(value) > 120 or any(ord(c) < 32 for c in value)):
            raise _blocked()
        if key == "birth_date":
            try:
                birthday = date.fromisoformat(value)
                if birthday.isoformat() != value or birthday >= date.today():
                    raise _blocked()
            except ValueError:
                raise _blocked() from None
        if key == "term" and (not value.isdigit() or not 1 <= int(value) <= 120):
            raise _blocked()
        if key in {"income", "amount"}:
            try:
                amount = Decimal(value)
                if not amount.is_finite() or not 0 <= amount <= 1000000 or (key == "amount" and amount <= 0):
                    raise _blocked()
            except InvalidOperation:
                raise _blocked() from None



def consent_payload(profile, fields, objective):
    """Public objective values are server-bound; never ask the user twice or
    allow a client to override amount/term in the authorized consultation."""
    known = {"amount": str(objective["amount"]), "term": str(objective["term_months"])}
    personal = set(fields) - set(known)
    if set(profile) != personal:
        raise _blocked()
    payload = {**profile, **{key: known[key] for key in fields if key in known}}
    validate_profile(payload, fields)
    return payload

def view(row):
    state = row["state"]
    if state == "SENDING" and datetime.now(timezone.utc) - row["authorized_at"] > timedelta(minutes=2):
        state = "SUBMISSION_UNCONFIRMED"
    return {"id": str(row["id"]), "provider": row["provider"], "state": state,
            "reference": row["reference"], "authorized_at": row["authorized_at"],
            "completed_at": row["completed_at"], "submitted": (
                False if state == "USER_ACTION_REQUIRED" and row["reference"] is None else
                None if state in {"SENDING", "SUBMISSION_UNCONFIRMED", "INCONCLUSIVE"} else True)}


class ApplicationAttempts:
    def __init__(self, db, registry=None, web_policies=None):
        self.db = db
        self.registry = REVIEWED_CHANNELS if registry is None else registry
        self.web_policies = (policies_from_env(os.getenv("SARELA_REVIEWED_WEB_CONSULTATIONS"))
                             if web_policies is None and registry is None else web_policies or ())

    def registry_for(self, source):
        """Use durable job observations, not transient UI observations or model guesses."""
        registry = dict(self.registry)
        for policy in self.web_policies:
            if policy.provider in registry:
                continue
            forms = [form for item in (source.get("result") or {}).get("results", [])
                     if _recent(item.get("observed_at")) and item.get("status") != "ERROR"
                     and not item.get("cached") and not item.get("memory_reused")
                     and provider_key(item.get("url", "")) == provider_key(policy.product_source)
                     and (item.get("public_screening") or {}).get("product_source") == policy.product_source
                     and item.get("navigation", {}).get("stop_reason") != "USER_ACTION_REQUIRED"
                     for form in item.get("observed_forms", [])
                     if form.get("source") == policy.page
                     and ("linked_pages" not in item.get("navigation", {}) or linked_form(policy.product_source, policy.page, item["navigation"]["linked_pages"]))
                     and form.get("kind") in {"CREDIT_PREQUALIFICATION", "CREDIT_EVALUATION"}
                     and form.get("verification_status") == "PUBLIC_PURPOSE_VERIFIED"
                     and not form.get("requires_intervention")]
            sets = {tuple(sorted(set(f.get("required_fields", [])))) for f in forms}
            if len(forms) == 1 and len(sets) == 1:
                fields = set(next(iter(sets)))
                # DNI document type is supported only with a corresponding DNI field.
                if fields and fields <= policy.allowed_fields and ("document_type" not in fields or "dni" in fields):
                    registry[policy.provider] = reviewed_channel(policy, fields)
        return registry

    def plan(self, source):
        from ..agents.credit.autonomous_browser import build_application_plan
        return build_application_plan(source, self.registry_for(source))

    def list(self, owner, task_id):
        with self.db.tx() as conn:
            rows = conn.execute("""SELECT * FROM credit_application_attempts
                WHERE user_id=%s AND task_id=%s ORDER BY authorized_at,id""",
                (owner, parse_id(task_id))).fetchall()
        return [view(row) for row in rows]

    def reserve(self, owner, task_id, approval):
        if approval.authorize is not True:
            raise _blocked()
        task = parse_id(task_id)
        with self.db.tx() as conn:
            # Serialize authorization limits across processes and jobs.
            if not conn.execute("SELECT id FROM app_users WHERE id=%s FOR UPDATE", (owner,)).fetchone():
                raise _blocked()
            source = conn.execute("""SELECT * FROM agent_tasks WHERE id=%s AND user_id=%s
                AND agent_type='credit' AND status='COMPLETED' AND available_at IS NOT NULL
                AND NOT memory_excluded FOR UPDATE""", (task, owner)).fetchone()
            if not source:
                raise _blocked()
            try:
                source_job = job(source)
                scope, channel = consent_scope(source_job, approval.provider, self.registry_for(source_job))
            except ValueError:
                raise _blocked() from None
            if approval.scope_id != scope["scope_id"]:
                raise _blocked()
            consent_payload(approval.profile, channel.connector.fields, scope["objective"])
            previous = conn.execute("""SELECT * FROM credit_application_attempts
                WHERE task_id=%s AND provider=%s AND user_id=%s""", (task, approval.provider, owner)).fetchone()
            if previous:
                # Never perform another external action, even for ambiguous outcomes.
                return previous, None, scope
            total = conn.execute("""SELECT count(*) AS total FROM credit_application_attempts
                WHERE user_id=%s AND authorized_at>now()-interval '24 hours'""", (owner,)).fetchone()["total"]
            if total >= 3:
                raise JobError(429, "APPLICATION_LIMIT")
            row = conn.execute("""INSERT INTO credit_application_attempts
                (id,task_id,user_id,provider,scope_id,scope,state)
                VALUES (%s,%s,%s,%s,%s,%s::jsonb,'SENDING') RETURNING *""",
                (uuid4(), task, owner, approval.provider, scope["scope_id"], json.dumps(scope))).fetchone()
            return row, channel, scope

    def finish(self, owner, attempt_id, state, reference):
        with self.db.tx() as conn:
            row = conn.execute("""UPDATE credit_application_attempts SET state=%s,reference=%s,completed_at=now()
                WHERE id=%s AND user_id=%s AND state='SENDING' RETURNING *""",
                (state, reference, attempt_id, owner)).fetchone()
            if not row:
                raise _blocked()
        return view(row)

    async def submit(self, owner, task_id, approval):
        row, channel, scope = await asyncio.to_thread(self.reserve, owner, task_id, approval)
        if channel is None:
            return view(row)
        state, reference = "SUBMISSION_UNCONFIRMED", None
        try:
            # Only the selected connector receives only the approved fields.
            receipt = await asyncio.wait_for(channel.connector.execute(
                consent_payload(approval.profile, channel.connector.fields, scope["objective"]),
                scope["objective"], str(row["id"])), timeout=20)
            if (isinstance(receipt, Receipt) and receipt.status in STATUSES
                    and isinstance(receipt.reference, str)
                    and re.fullmatch(r"[a-zA-Z0-9._:-]{1,120}", receipt.reference)):
                state, reference = receipt.status, receipt.reference
        except PreflightBlocked:
            state = "USER_ACTION_REQUIRED"
        except Exception:
            pass  # Do not log provider responses or retry uncertain submissions.
        return await asyncio.to_thread(self.finish, owner, row["id"], state, reference)
