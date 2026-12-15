"""Credit history API compatible with the Angular product hub."""
from enum import Enum


class Status(str, Enum):
    CREATED = "CREATED"
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    WAITING_FOR_USER = "WAITING_FOR_USER"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"


TERMINAL = {"COMPLETED", "FAILED", "CANCELLED", "EXPIRED"}


def card(row, detail=False):
    result = row["result"]
    return {
        "id": row["id"], "agent": row["agent_type"], "status": row["status"],
        "objective": row["objective"], "createdAt": row["created_at"],
        "updatedAt": row["updated_at"], "progress": row["progress"],
        "activity": row["activity"], "quality": result.get("completion") if isinstance(result, dict) else None,
        "cancellable": row["available_at"] is not None and row["status"] not in TERMINAL,
        "resumable": not row["memory_excluded"] and (result is not None or row["status"] in TERMINAL),
        "result": result if detail else None,
    }


class History:
    def __init__(self, db):
        self.db = db

    def list(self, owner, status, page):
        with self.db.tx() as conn:
            rows = conn.execute("""
                SELECT id,agent_type,status,objective,created_at,updated_at,progress,
                    activity,result,available_at,memory_excluded
                FROM agent_tasks WHERE user_id=%s AND agent_type='credit'
                AND (%s::varchar IS NULL OR status=%s)
                ORDER BY updated_at DESC,id DESC LIMIT 12 OFFSET %s
            """, (owner, status, status, page * 12)).fetchall()
        return [card(row) for row in rows]

    def detail(self, owner, task_id):
        with self.db.tx() as conn:
            row = conn.execute("""
                SELECT id,agent_type,status,objective,created_at,updated_at,progress,
                    activity,result,available_at,memory_excluded
                FROM agent_tasks WHERE user_id=%s AND id=%s AND agent_type='credit'
            """, (owner, task_id)).fetchone()
        return card(row, True) if row else None
