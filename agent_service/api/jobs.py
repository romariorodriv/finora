"""Public credit queue operations on the existing durable PostgreSQL tables.

Worker lease, research checkpoint and application intent endpoints are not part
of this module. They must be migrated before the candidate API is deployed.
"""
from decimal import Decimal
from enum import Enum
import json
import os
import re
from uuid import UUID, uuid4

from pydantic import BaseModel, Field

from .history import TERMINAL


class Purpose(str, Enum):
    personal = "personal"
    vehicle = "vehicle"
    business = "business"
    debt = "debt"
    housing = "housing"
    other = "other"
    card = "card"


class Objective(BaseModel):
    amount: Decimal | None = Field(default=None, ge=Decimal("0.01"), le=Decimal("1000000"))
    term_months: int | None = Field(default=None, ge=1, le=120)
    purpose: Purpose | None = None
    research_only: bool = False
    previous_task_id: UUID | None = None

    def json_objective(self):
        payload = {"research_only": self.research_only}
        if self.amount is not None:
            # JSON decimal, not a string: preserve the exact request for JSONB.
            payload["amount"] = self.amount
        if self.term_months is not None:
            payload["term_months"] = self.term_months
        if self.purpose is not None:
            payload["purpose"] = self.purpose.value
        return payload


def encode_objective(payload):
    amount = payload.get("amount")
    rest = json.dumps({k: v for k, v in payload.items() if k != "amount"}, allow_nan=False)
    return rest if amount is None else rest[:-1] + ',"amount":' + str(amount) + "}"


class JobError(Exception):
    def __init__(self, status, code):
        self.status, self.code = status, code


def not_found():
    return JobError(404, "TASK_NOT_FOUND")


def parse_id(value):
    if not re.fullmatch(r"[0-9a-f]{32}", value):
        raise not_found()
    return UUID(hex=value)


def job(row):
    return {"id": row["id"].hex, "agent": row["agent_type"],
            "state": {"RUNNING": "INVESTIGATING", "WAITING_FOR_USER": "WAITING_DATA"}.get(row["status"], row["status"]),
            "objective": row["objective"], "activity": row["activity"] or {},
            "result": row["result"], "parentTaskId": row["parent_task_id"]}


class CreditJobs:
    def __init__(self, db):
        self.db = db
        self.rpm = max(1, int(os.getenv("SARELA_RESEARCH_RPM", "6")))

    def enqueue(self, owner, objective, key):
        if key is not None and not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", key):
            raise JobError(400, "INVALID_TASK")
        payload = encode_objective(objective.json_objective())
        parent = objective.previous_task_id
        with self.db.tx() as conn:
            # Same owner-row lock as Spring, so duplicate submissions serialize.
            if not conn.execute("SELECT id FROM app_users WHERE id=%s FOR UPDATE", (owner,)).fetchone():
                raise JobError(401, "ACCOUNT_NOT_FOUND")
            if key is not None:
                previous = conn.execute("""
                    SELECT *,objective=%s::jsonb AND parent_task_id IS NOT DISTINCT FROM %s AS same
                    FROM agent_tasks WHERE user_id=%s AND agent_type='credit' AND idempotency_key=%s
                """, (payload, parent, owner, key)).fetchone()
                if previous:
                    if not previous["same"]:
                        raise JobError(409, "TASK_KEY_CONFLICT")
                    return job(previous)
            if parent is not None and not conn.execute("""
                SELECT id FROM agent_tasks WHERE id=%s AND user_id=%s AND agent_type='credit'
                AND NOT memory_excluded AND (result IS NOT NULL OR status IN ('COMPLETED','FAILED','CANCELLED','EXPIRED'))
            """, (parent, owner)).fetchone():
                raise not_found()
            if key is None:
                previous = conn.execute("""
                    SELECT * FROM agent_tasks WHERE user_id=%s AND agent_type='credit'
                    AND available_at IS NOT NULL AND status IN ('QUEUED','RUNNING')
                    AND objective=%s::jsonb AND parent_task_id IS NOT DISTINCT FROM %s
                    ORDER BY created_at,id LIMIT 1
                """, (owner, payload, parent)).fetchone()
                if previous:
                    return job(previous)
            active = conn.execute("""
                SELECT count(*) AS total FROM agent_tasks WHERE user_id=%s AND available_at IS NOT NULL
                AND status IN ('QUEUED','RUNNING')
            """, (owner,)).fetchone()["total"]
            if active >= 8:
                raise JobError(429, "TASK_QUEUE_FULL")
            recent = conn.execute("""
                SELECT count(*) AS total FROM agent_tasks WHERE user_id=%s AND agent_type='credit'
                AND created_at>clock_timestamp()-interval '60 seconds'
            """, (owner,)).fetchone()["total"]
            if recent >= self.rpm:
                raise JobError(429, "RESEARCH_LIMIT")
            task_id = uuid4()
            row = conn.execute("""
                INSERT INTO agent_tasks(id,user_id,agent_type,objective,status,priority,progress,
                    created_at,updated_at,available_at,parent_task_id,version,idempotency_key,memory_excluded)
                VALUES (%s,%s,'credit',%s::jsonb,'QUEUED',0,0,now(),now(),now(),%s,0,%s,false)
                RETURNING *
            """, (task_id, owner, payload, parent, key)).fetchone()
            conn.execute("""
                INSERT INTO agent_task_events(task_id,event_type,status,progress,created_at)
                VALUES (%s,'CREATED','CREATED',0,now()),(%s,'STATUS_CHANGED','QUEUED',0,now())
            """, (task_id, task_id))
            return job(row)

    def get(self, owner, value):
        with self.db.tx() as conn:
            row = conn.execute("""
                SELECT * FROM agent_tasks WHERE user_id=%s AND id=%s AND agent_type='credit'
                AND available_at IS NOT NULL
            """, (owner, parse_id(value))).fetchone()
        if not row:
            raise not_found()
        return job(row)

    def cancel(self, owner, value):
        with self.db.tx() as conn:
            row = conn.execute("""
                SELECT * FROM agent_tasks WHERE user_id=%s AND id=%s AND agent_type='credit'
                AND available_at IS NOT NULL FOR UPDATE
            """, (owner, parse_id(value))).fetchone()
            if not row:
                raise not_found()
            if row["status"] == "CANCELLED":
                return job(row)
            if row["status"] in TERMINAL:
                raise JobError(409, "INVALID_TASK_TRANSITION")
            run_id = None
            if row["status"] == "RUNNING":
                run = conn.execute("""
                    SELECT id FROM agent_task_runs WHERE task_id=%s ORDER BY attempt DESC LIMIT 1 FOR UPDATE
                """, (row["id"],)).fetchone()
                if not run:
                    raise JobError(409, "INVALID_TASK_TRANSITION")
                run_id = run["id"]
                conn.execute("UPDATE agent_task_runs SET status='CANCELLED',finished_at=now() WHERE id=%s", (run_id,))
            row = conn.execute("""
                UPDATE agent_tasks SET status='CANCELLED',completed_at=now(),updated_at=now(),
                    result=NULL,version=version+1 WHERE id=%s RETURNING *
            """, (row["id"],)).fetchone()
            conn.execute("""
                INSERT INTO agent_task_events(task_id,run_id,event_type,status,progress,created_at)
                VALUES (%s,%s,'STATUS_CHANGED','CANCELLED',%s,now())
            """, (row["id"], run_id, row["progress"]))
            return job(row)
