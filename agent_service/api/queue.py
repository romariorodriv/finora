"""PostgreSQL credit worker queue using the existing task and run schema.

All writes are fenced by task/run/worker and a database-clock lease. The
admission advisory lock is the same as Spring's. Only read-only credit research
is admitted; application submissions must use a separate consent ledger.
"""
from collections import Counter
from datetime import timedelta
from hashlib import sha256
import json
import logging
import os
import re
from uuid import uuid4
from urllib.parse import urlsplit

from .jobs import JobError
from .public_knowledge import publish
from ..core.budget import integer_env
from ..core.institution_domains import site_key
from ..core.public_memory import canonical

logger = logging.getLogger(__name__)


def conflict():
    return JobError(409, "TASK_LEASE_LOST")


def json_size(value):
    return len(json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode())


def valid_object(value, limit):
    if not isinstance(value, dict):
        return False
    try:
        return json_size(value) <= limit
    except (ValueError, TypeError, RecursionError):
        return False


def encoded(value):
    return None if value is None else json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def check_activity(value):
    if value is not None and (not valid_object(value, 8192) or len(value) > 48
                              or any(not isinstance(v, str) for v in value.values())):
        raise JobError(400, "INVALID_TASK_ACTIVITY")


def check_state(value):
    if (not valid_object(value, 1200000) or type(value.get("version")) is not int or value["version"] != 1
            or not isinstance(value.get("budget"), dict) or "checkpoint" not in value
            or (value["checkpoint"] is not None and not isinstance(value["checkpoint"], dict))):
        raise JobError(400, "INVALID_RESEARCH_STATE")


def fingerprint(body):
    return sha256(json.dumps(body, sort_keys=True, ensure_ascii=False, allow_nan=False,
                             separators=(",", ":")).encode()).hexdigest()


class CreditQueue:
    def __init__(self, db):
        self.db = db
        self.global_limit = integer_env("SARELA_TASK_GLOBAL_CONCURRENCY", 1, 1, 32)
        self.owner_limit = min(self.global_limit, integer_env("SARELA_TASK_USER_CONCURRENCY", 1, 1, 32))
        self.seconds = integer_env("SARELA_TASK_LEASE_SECONDS", 30, 6, 300)
        self.max_attempts = integer_env("SARELA_TASK_MAX_ATTEMPTS", 3, 1, 10)
        self.retry_seconds = integer_env("SARELA_TASK_RETRY_SECONDS", 5, 1, 3600)
        self.retry_max = max(self.retry_seconds, integer_env("SARELA_TASK_MAX_RETRY_SECONDS", 60, 1, 3600))

    @staticmethod
    def now(conn):
        return conn.execute("SELECT clock_timestamp() AS at").fetchone()["at"]

    @staticmethod
    def lock(conn, task_id):
        return conn.execute("SELECT * FROM agent_tasks WHERE id=%s AND agent_type='credit' FOR UPDATE",
                            (task_id,)).fetchone()

    @staticmethod
    def run(conn, task_id, run_id, worker):
        return conn.execute("""SELECT * FROM agent_task_runs WHERE id=%s AND task_id=%s
            AND worker_id=%s FOR UPDATE""", (run_id, task_id, worker)).fetchone()

    @staticmethod
    def require(task, run, now):
        if (not task or not run or task["status"] != "RUNNING" or run["status"] != "RUNNING"
                or not run["lease_until"] or run["lease_until"] <= now):
            raise conflict()

    @staticmethod
    def transition(conn, task, run_id, status, result, now, available=None):
        conn.execute("""UPDATE agent_tasks SET status=%s,progress=%s,result=%s::jsonb,
            started_at=CASE WHEN %s='RUNNING' THEN coalesce(started_at,%s) ELSE started_at END,
            completed_at=CASE WHEN %s IN ('COMPLETED','FAILED','CANCELLED','EXPIRED') THEN %s ELSE completed_at END,
            available_at=coalesce(%s,available_at),updated_at=%s,version=version+1
            WHERE id=%s""", (status, 100 if status == "COMPLETED" else task["progress"], encoded(result),
                            status, now, status, now, available, now, task["id"]))
        conn.execute("""INSERT INTO agent_task_events(task_id,run_id,event_type,status,progress,created_at)
            VALUES (%s,%s,'STATUS_CHANGED',%s,%s,%s)""",
            (task["id"], run_id, status, 100 if status == "COMPLETED" else task["progress"], now))

    def retry(self, conn, task, run, error, now, run_status="FAILED"):
        conn.execute("UPDATE agent_task_runs SET status=%s,finished_at=%s,error_code=%s WHERE id=%s",
                     (run_status, now, error, run["id"]))
        if run["attempt"] >= self.max_attempts:
            self.transition(conn, task, run["id"], "FAILED", None, now)
        else:
            delay = min(self.retry_max, self.retry_seconds * (2 ** (run["attempt"] - 1)))
            self.transition(conn, task, run["id"], "QUEUED", None, now, now + timedelta(seconds=delay))

    def recover(self, conn, now):
        candidates = conn.execute("""SELECT t.id FROM agent_tasks t JOIN agent_task_runs r ON r.task_id=t.id
            WHERE t.agent_type='credit' AND t.status='RUNNING' AND t.available_at IS NOT NULL
            AND r.status='RUNNING' AND (r.lease_until IS NULL OR r.lease_until<=%s)
            ORDER BY t.id LIMIT 32 FOR UPDATE OF t SKIP LOCKED""", (now,)).fetchall()
        for row in candidates:
            task = self.lock(conn, row["id"])
            run = conn.execute("""SELECT * FROM agent_task_runs WHERE task_id=%s AND status='RUNNING'
                ORDER BY attempt DESC LIMIT 1 FOR UPDATE""", (task["id"],)).fetchone()
            if run and (run["lease_until"] is None or run["lease_until"] <= now):
                self.retry(conn, task, run, "LEASE_EXPIRED", now, "EXPIRED")

    def lease(self, conn, task, run):
        now = self.now(conn)
        elapsed = conn.execute("""SELECT coalesce(sum(greatest(0,extract(epoch FROM
            (least(coalesce(finished_at,%s),coalesce(lease_until,%s))-started_at))*1000)),0) AS ms
            FROM agent_task_runs WHERE task_id=%s""", (now, now, task["id"])).fetchone()["ms"]
        return {"taskId": task["id"], "runId": run["id"], "agent": task["agent_type"],
                "objective": task["objective"], "leaseSeconds": self.seconds, "attempt": run["attempt"],
                "elapsedMillis": int(elapsed), "researchRevision": run["research_revision"],
                "researchState": run["research_state"]}

    def claim(self, worker, agents):
        if "credit" not in agents:
            return None
        with self.db.tx() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(73910652019)")
            now = self.now(conn)
            self.recover(conn, now)
            previous = conn.execute("""SELECT r.task_id FROM agent_task_runs r
                WHERE r.worker_id=%s AND r.status='RUNNING'""", (worker,)).fetchone()
            if previous:
                task = self.lock(conn, previous["task_id"])
                if not task or task["status"] != "RUNNING":
                    return None
                run = conn.execute("""SELECT * FROM agent_task_runs WHERE task_id=%s AND worker_id=%s
                    AND status='RUNNING' ORDER BY attempt DESC LIMIT 1 FOR UPDATE""",
                    (task["id"], worker)).fetchone()
                if not run or not run["lease_until"] or run["lease_until"] <= self.now(conn):
                    return None
                return self.lease(conn, task, run)
            active = conn.execute("""SELECT count(*) AS total FROM agent_task_runs
                WHERE status='RUNNING' AND lease_until>%s""", (now,)).fetchone()["total"]
            if active >= self.global_limit:
                return None
            task = conn.execute("""SELECT t.* FROM agent_tasks t
                WHERE t.status='QUEUED' AND t.agent_type='credit' AND t.available_at<=%s
                  AND (SELECT count(*) FROM agent_task_runs r JOIN agent_tasks owned ON owned.id=r.task_id
                       WHERE owned.user_id=t.user_id AND r.status='RUNNING' AND r.lease_until>%s)<%s
                ORDER BY t.priority DESC,t.available_at,t.created_at,t.id
                LIMIT 1 FOR UPDATE OF t SKIP LOCKED""", (now, now, self.owner_limit)).fetchone()
            if not task:
                return None
            previous = conn.execute("""SELECT * FROM agent_task_runs WHERE task_id=%s
                ORDER BY attempt DESC LIMIT 1""", (task["id"],)).fetchone()
            now = self.now(conn)
            attempt = previous["attempt"] + 1 if previous else 1
            run = conn.execute("""INSERT INTO agent_task_runs(id,task_id,attempt,status,started_at,
                worker_id,heartbeat_at,lease_until,research_revision,research_state)
                VALUES (%s,%s,%s,'RUNNING',%s,%s,%s,%s,0,%s::jsonb) RETURNING *""",
                (uuid4(), task["id"], attempt, now, worker, now, now+timedelta(seconds=self.seconds),
                 encoded(previous["research_state"]) if previous else None)).fetchone()
            conn.execute("UPDATE agent_tasks SET activity=NULL WHERE id=%s", (task["id"],))
            self.transition(conn, task, run["id"], "RUNNING", None, now)
            return self.lease(conn, task, run)

    def heartbeat(self, task_id, run_id, worker, activity):
        check_activity(activity)
        with self.db.tx() as conn:
            task, run = self.lock(conn, task_id), self.run(conn, task_id, run_id, worker)
            now = self.now(conn)
            self.require(task, run, now)
            conn.execute("UPDATE agent_task_runs SET heartbeat_at=%s,lease_until=%s WHERE id=%s",
                         (now, now+timedelta(seconds=self.seconds), run_id))
            if activity is not None:
                conn.execute("UPDATE agent_tasks SET activity=%s::jsonb,version=version+1 WHERE id=%s",
                             (encoded(activity), task_id))

    def research(self, task_id, run_id, worker, write_id, revision, state):
        check_state(state)
        with self.db.tx() as conn:
            task, run = self.lock(conn, task_id), self.run(conn, task_id, run_id, worker)
            self.require(task, run, self.now(conn))
            old = run["research_revision"]
            if run["research_write_id"] == write_id and revision == old-1 and run["research_state"] == state:
                return
            if revision != old or run["research_write_id"] == write_id:
                raise JobError(409, "INVALID_TASK_TRANSITION")
            conn.execute("""UPDATE agent_task_runs SET research_state=%s::jsonb,
                research_revision=research_revision+1,research_write_id=%s WHERE id=%s""",
                (encoded(state), write_id, run_id))

    def context(self, task_id, run_id, worker):
        with self.db.tx() as conn:
            task, run = self.lock(conn, task_id), self.run(conn, task_id, run_id, worker)
            now = self.now(conn)
            self.require(task, run, now)
            # Only structured public knowledge, never personal profile/history, enters research.
            purpose = task["objective"].get("purpose", "general")
            purpose = "personal" if purpose in {"other", "general"} else purpose
            rows = conn.execute("""SELECT source_url,kind,topic,content,verified_at,expires_at,needs_review
                FROM (SELECT *,row_number() OVER (PARTITION BY kind ORDER BY
                    (expires_at>%s AND NOT needs_review) DESC,(topic=%s) DESC,verified_at DESC,id) AS rank
                    FROM agent_public_knowledge WHERE topic IN (%s,'general')
                    AND verified_at>%s-interval '30 days'
                    AND (kind<>'FORM' OR content->'forms'<>'[]'::jsonb)) ranked WHERE rank<=40
                ORDER BY CASE kind WHEN 'PRODUCT_TERMS' THEN 0 WHEN 'FORM' THEN 1 ELSE 2 END,rank""",
                (now,purpose,purpose,now)).fetchall()
            facts = []
            counts, sites = Counter(), Counter()
            for r in rows:
                safe_url = canonical(r["source_url"])
                site = site_key(urlsplit(safe_url).hostname) if safe_url else None
                kind = r["kind"]
                if not site or counts[kind] >= {"PRODUCT_TERMS": 10, "FORM": 8, "ROUTE": 8}[kind] or sites[(site,kind)] >= 2:
                    continue
                fact = {"sourceUrl":r["source_url"], "kind":kind, "topic":r["topic"],
                        "content":r["content"], "verifiedAt":r["verified_at"].isoformat(),
                        "expiresAt":r["expires_at"].isoformat(),
                        "verification":"EXPIRED" if r["expires_at"]<=now else
                        ("NEEDS_REVIEW" if r["needs_review"] else "PUBLICLY_OBSERVED")}
                if json_size([*facts,fact]) > 14000:
                    continue
                facts.append(fact)
                counts[kind] += 1
                sites[(site,kind)] += 1
            return {"resolution":"NONE","candidates":[],"relatedTask":None,"preferences":[],
                    "publicKnowledge":facts,"payloadBytes":json_size(facts)}

    def complete(self, task_id, run_id, worker, completion):
        outcome, result, activity, error = (completion.get(k) for k in ("outcome","result","activity","errorCode"))
        if outcome not in {"SUCCEEDED","WAITING_FOR_USER","FAILED","RETRY"}:
            raise JobError(400,"INVALID_TASK_RESULT")
        if result is not None and not valid_object(result,1048576):
            raise JobError(400,"INVALID_TASK_RESULT")
        check_activity(activity)
        if error is not None and not re.fullmatch(r"[A-Z][A-Z0-9_]{0,39}",error):
            raise JobError(400,"INVALID_TASK_RESULT")
        digest = fingerprint({"outcome":outcome,"result":result,"activity":activity,"errorCode":error})
        with self.db.tx() as conn:
            task, run = self.lock(conn, task_id), self.run(conn, task_id, run_id, worker)
            if task and run and run["completion_digest"] == digest:
                return
            now = self.now(conn)
            self.require(task, run, now)
            conn.execute("UPDATE agent_tasks SET activity=%s::jsonb WHERE id=%s",(encoded(activity),task_id))
            conn.execute("UPDATE agent_task_runs SET completion_digest=%s WHERE id=%s",(digest,run_id))
            if outcome != "RETRY" and run.get("research_state"):
                checkpoint=run["research_state"].get("checkpoint")
                if isinstance(checkpoint,dict):
                    # Public memory is auxiliary. An integrity violation in its
                    # bounded batch must not roll back the fenced job completion.
                    # A nested transaction rolls back only the cache savepoint.
                    from psycopg import IntegrityError
                    try:
                        with conn.transaction():
                            publish(conn,checkpoint.get("result"),now)
                    except IntegrityError as exc:
                        logger.warning("public_knowledge_write_skipped sqlstate=%s", exc.sqlstate)
            if outcome == "RETRY":
                self.retry(conn, task, run, error, now)
            else:
                status = {"SUCCEEDED":"COMPLETED","WAITING_FOR_USER":"WAITING_FOR_USER","FAILED":"FAILED"}[outcome]
                conn.execute("UPDATE agent_task_runs SET status=%s,finished_at=%s,error_code=%s WHERE id=%s",
                             (status,now,error if status=="FAILED" else None,run_id))
                self.transition(conn,task,run_id,status,result,now)
