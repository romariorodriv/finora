"""Retain access and deletion for previously saved Credit data.

New legacy simulation submissions and collection of optional employment data are
disabled. The actual application flow uses its own explicit consent.
"""
from dataclasses import replace
from datetime import datetime,timezone
import os
from uuid import UUID
from fastapi import APIRouter,Depends,Response,HTTPException
from pydantic import BaseModel
from .security import Google
from .jobs import JobError


class Decision(BaseModel):
    scope:str
    authorize:bool


def state(r):
    if r["outcome"]:
        return r["outcome"]
    if r["intent_at"]:
        return "SUBMISSION_UNCONFIRMED"
    if r["revoked_at"]:
        return "CANCELLED"
    if r["expires_at"]<=datetime.now(timezone.utc):
        return "EXPIRED"
    if r["execution"]:
        return "QUEUED"
    return "AUTHORIZED" if r["authorized_at"] else "WAITING_FOR_CONSENT"


def review(r):
    return {"id":r["id"],"source":r["source_id"],"scope":r["scope"],"state":state(r),
            "expiresAt":r["expires_at"],"authorizedAt":r["authorized_at"],"revokedAt":r["revoked_at"],
            "intentAt":r["intent_at"],"evidence":r["evidence"],"resolvedAt":r["resolved_at"]}


def router(db,settings,current,origin):
    routes=APIRouter(prefix="/api/v1/agents")
    secret=os.getenv("SARELA_REQUIREMENT_KEY","")
    cipher=Google(replace(settings,encryption_key=secret)) if len(secret.strip())>=32 else None

    @routes.get("/applications/simulation")
    def simulation(profile=Depends(current)):
        return False

    @routes.get("/applications")
    def applications(profile=Depends(current)):
        with db.tx() as conn:
            rows=conn.execute("""SELECT c.* FROM credit_consents c JOIN agent_tasks t ON t.id=c.source_id
                WHERE t.user_id=%s ORDER BY c.created_at DESC LIMIT 50""",(profile["userId"],)).fetchall()
        return [review(r) for r in rows]

    @routes.post("/applications/{item}/decision",dependencies=[Depends(origin)])
    def decide(item:UUID,body:Decision,profile=Depends(current)):
        if body.authorize:
            raise JobError(409,"APPLICATION_BLOCKED")
        with db.tx() as conn:
            row=conn.execute("""SELECT c.* FROM credit_consents c JOIN agent_tasks t ON t.id=c.source_id
                WHERE c.id=%s AND t.user_id=%s FOR UPDATE OF c""",(item,profile["userId"])).fetchone()
            if not row or row["scope"]!=body.scope or row["intent_at"] or row["revoked_at"] or row["outcome"]:
                raise JobError(409,"APPLICATION_BLOCKED")
            updated=conn.execute("""UPDATE credit_consents SET revoked_at=now(),revision=revision+1
                WHERE id=%s RETURNING *""",(item,)).fetchone()
        return review(updated)

    @routes.get("/requirements")
    def requirements(task:UUID|None=None,profile=Depends(current)):
        with db.tx() as conn:
            rows=conn.execute("""SELECT id,employment_cipher,employment_expiry FROM agent_tasks
                WHERE user_id=%s AND employment_expiry>now() AND (%s::uuid IS NULL OR id=%s)
                ORDER BY employment_expiry DESC LIMIT 100""",(profile["userId"],task,task)).fetchall()
        results=[]
        for r in rows:
            # Missing encryption configuration must not fabricate a value or collect it again.
            if cipher is None:
                continue
            try:
                prefix,value=cipher.decrypt(r["employment_cipher"]).split("/",1)
                if prefix!=str(r["id"]) or value not in {"DEPENDENT","INDEPENDENT"}:
                    continue
                results.append({"task":r["id"],"employment":value,"until":r["employment_expiry"]})
            except Exception:
                continue
        return results

    @routes.delete("/requirements/{task}",dependencies=[Depends(origin)],status_code=204)
    def forget_requirement(task:UUID,profile=Depends(current)):
        with db.tx() as conn:
            conn.execute("""UPDATE agent_tasks SET employment_cipher=NULL,employment_expiry=NULL,version=version+1
                WHERE id=%s AND user_id=%s""",(task,profile["userId"]))
        return Response(status_code=204)

    @routes.get("/memory/preferences")
    def preferences(scope:str="credit",profile=Depends(current)):
        if scope not in {"credit","shared"}:
            raise HTTPException(400,"INVALID_SCOPE")
        with db.tx() as conn:
            rows=conn.execute("""SELECT scope,kind,preference_value FROM agent_memories WHERE owner_id=%s
                AND scope IN (%s,'shared') AND expires_at>now() ORDER BY scope,kind LIMIT 8""",
                (profile["userId"],scope)).fetchall()
        return [{"scope":r["scope"],"kind":r["kind"],"value":r["preference_value"]} for r in rows]

    @routes.delete("/memory/preferences/{scope}/{kind}",dependencies=[Depends(origin)],status_code=204)
    def forget_preference(scope:str,kind:str,profile=Depends(current)):
        if scope not in {"credit","shared"} or kind not in {"LANGUAGE","PRESENTATION","INTERACTION","GOAL"}:
            raise HTTPException(400,"INVALID_SCOPE")
        with db.tx() as conn:
            conn.execute("DELETE FROM agent_memories WHERE owner_id=%s AND scope=%s AND kind=%s",
                         (profile["userId"],scope,kind))
        return Response(status_code=204)

    return routes
