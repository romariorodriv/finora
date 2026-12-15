"""Active Credit compatibility endpoints on the pre-existing PostgreSQL schema."""
from decimal import Decimal
from typing import Literal
from uuid import UUID, uuid4
from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from .jobs import JobError, job, parse_id
from .queue import encoded
from ..agents.credit.profile import FinancialProfile
from ..agents.credit.affordability import estimate


class Followup(BaseModel):
    provider: Literal["BCP","Interbank","BBVA","Scotiabank","Mibanco","Caja Arequipa","Prestamype","Merite","Solventa","Wandoo"]
    status: Literal["NOT_VERIFIED","USER_REPORTED_WAITING_EMAIL","USER_REPORTED_OFFER","USER_REPORTED_NO_OFFER","USER_REPORTED_MORE_DATA"]
    consent: Literal[True]


class Budget(BaseModel):
    income: Decimal = Field(ge=0,le=10000000)
    expenses: Decimal = Field(ge=0,le=10000000)
    payments: Decimal = Field(ge=0,le=10000000)
    amount: Decimal | None = Field(default=None,ge=Decimal(".01"),le=1000000)
    termMonths: int | None = Field(default=None,ge=1,le=120)
    purpose: Literal["personal","vehicle","business","debt","housing","other","card"] | None = None
    consent: Literal[True]


class Snapshot(BaseModel):
    profile: FinancialProfile
    amount: float = Field(ge=.01,le=1000000,allow_inf_nan=False)
    term_months: int = Field(ge=1,le=120)
    consent: Literal[True]


class Finish(BaseModel):
    amount: float = Field(ge=.01,le=1000000,allow_inf_nan=False)
    term_months: int | None = Field(default=None,ge=1,le=120)
    consent: Literal[True]


class PilotFeedback(BaseModel):
    rating: int = Field(ge=1,le=5)
    outcome: Literal["NOT_CONTACTED","CONTACTED","OFFER_RECEIVED","NO_OFFER","FUNDED"]
    comment: str | None = Field(default=None,max_length=500)


def feedback_view(row):
    return {"id":row["id"],"userId":row["user_id"],"jobId":row["job_id"],
            "profileJson":row["profile_json"],"resultJson":row["result_json"],
            "createdAt":row["created_at"],"rating":row["rating"],"outcome":row["outcome"],"comment":row["comment"]}


def memory_view(row):
    if not row:
        return None
    return {**{k:row[k] for k in ("income","expenses","payments","amount","purpose")},
            "userId":row["user_id"],"termMonths":row["term_months"],"updatedAt":row["updated_at"]}


def followup_view(row):
    messages={"USER_REPORTED_WAITING_EMAIL":"Indicaste que responderá por correo; Sarela no lee tu correo.",
              "USER_REPORTED_OFFER":"Indicaste que recibiste una oferta; Sarela aún no la verificó.",
              "USER_REPORTED_NO_OFFER":"Indicaste que no hay oferta disponible.",
              "USER_REPORTED_MORE_DATA":"Indicaste que piden datos adicionales; usa el canal oficial."}
    return {"id":row["id"],"provider":row["provider"],"status":row["status"],"updatedAt":row["updated_at"],
            "message":messages.get(row["status"],"No se han enviado tus datos.")}


def lock_user(conn, owner):
    if not conn.execute("SELECT id FROM app_users WHERE id=%s FOR UPDATE",(owner,)).fetchone():
        raise JobError(401,"ACCOUNT_NOT_FOUND")


def router(db,current,origin):
    routes=APIRouter(prefix="/api/v1/agents/credit")
    writes=[Depends(origin)]

    @routes.get("/followup/channels")
    def channels(profile=Depends(current)):
        return [{"provider":"BCP","status":"USER_ACTION_REQUIRED",
                 "officialGuide":"https://www.viabcp.com/ayuda-bcp/prestamos/como-se-si-tengo-un-prestamo-pre-aprobado-en-bcp",
                 "message":"Consulta directamente en el canal oficial; Sarela aún no lo automatiza."}]

    @routes.get("/followup")
    def followups(profile=Depends(current)):
        with db.tx() as conn:
            rows=conn.execute("SELECT * FROM credit_followup WHERE user_id=%s ORDER BY updated_at DESC LIMIT 50",
                              (profile["userId"],)).fetchall()
        return [followup_view(row) for row in rows]

    @routes.put("/followup",dependencies=writes)
    def save_followup(body:Followup,profile=Depends(current)):
        owner=profile["userId"]
        with db.tx() as conn:
            lock_user(conn,owner)
            row=conn.execute("""INSERT INTO credit_followup(id,user_id,provider,status,updated_at)
              VALUES (%s,%s,%s,%s,now()) ON CONFLICT(user_id,provider) DO UPDATE
              SET status=excluded.status,updated_at=now() RETURNING *""",(uuid4(),owner,body.provider,body.status)).fetchone()
        return followup_view(row)

    @routes.delete("/followup/{item}",dependencies=writes,status_code=204)
    def delete_followup(item:UUID,profile=Depends(current)):
        with db.tx() as conn:
            if not conn.execute("DELETE FROM credit_followup WHERE id=%s AND user_id=%s RETURNING id",
                                (item,profile["userId"])).fetchone():
                raise JobError(404,"TASK_NOT_FOUND")
        return Response(status_code=204)

    @routes.get("/memory")
    def get_budget(profile=Depends(current)):
        with db.tx() as conn:
            return memory_view(conn.execute("SELECT * FROM credit_memory WHERE user_id=%s",(profile["userId"],)).fetchone())

    @routes.put("/memory",dependencies=writes)
    def put_budget(body:Budget,profile=Depends(current)):
        owner=profile["userId"]
        with db.tx() as conn:
            lock_user(conn,owner)
            row=conn.execute("""INSERT INTO credit_memory(user_id,income,expenses,payments,amount,term_months,purpose,updated_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,now()) ON CONFLICT(user_id) DO UPDATE SET income=excluded.income,
                expenses=excluded.expenses,payments=excluded.payments,amount=excluded.amount,
                term_months=excluded.term_months,purpose=excluded.purpose,updated_at=now() RETURNING *""",
                (owner,body.income,body.expenses,body.payments,body.amount,body.termMonths,body.purpose)).fetchone()
        return memory_view(row)

    @routes.delete("/memory",dependencies=writes,status_code=204)
    def delete_budget(profile=Depends(current)):
        with db.tx() as conn:
            conn.execute("DELETE FROM credit_memory WHERE user_id=%s",(profile["userId"],))
        return Response(status_code=204)

    @routes.get("/pilot/history")
    def pilot_history(profile=Depends(current)):
        with db.tx() as conn:
            rows=conn.execute("SELECT * FROM credit_pilot_records WHERE user_id=%s ORDER BY created_at DESC LIMIT 20",
                              (profile["userId"],)).fetchall()
        return [feedback_view(r) for r in rows]

    @routes.post("/jobs/{task}/finish",dependencies=writes)
    def finish(task:str,body:Finish,profile=Depends(current)):
        from ..core.tasks import finish_summary
        from ..runtime import orchestrator
        from .queue import CreditQueue
        with db.tx() as conn:
            row=conn.execute("""SELECT * FROM agent_tasks WHERE id=%s AND user_id=%s
                AND agent_type='credit' AND status='WAITING_FOR_USER' AND available_at IS NOT NULL FOR UPDATE""",
                (parse_id(task),profile["userId"])).fetchone()
            if not row:
                raise JobError(409,"INVALID_TASK_TRANSITION")
            try:
                result=finish_summary(orchestrator.get("credit"),job(row),body.amount,body.consent,body.term_months)
            except ValueError:
                raise JobError(400,"INVALID_TASK_RESULT") from None
            CreditQueue.transition(conn,row,None,"COMPLETED",result,CreditQueue.now(conn))
            current_row=conn.execute("SELECT * FROM agent_tasks WHERE id=%s",(row["id"],)).fetchone()
        return job(current_row)

    @routes.post("/jobs/{task}/snapshot",dependencies=writes)
    def snapshot(task:str,body:Snapshot,profile=Depends(current)):
        owner=profile["userId"]
        with db.tx() as conn:
            lock_user(conn,owner)
            row=conn.execute("""SELECT * FROM agent_tasks WHERE id=%s AND user_id=%s
                AND agent_type='credit' AND status='COMPLETED' AND result IS NOT NULL FOR UPDATE""",
                (parse_id(task),owner)).fetchone()
            if not row:
                raise JobError(404,"TASK_NOT_FOUND")
            result=job(row)
            result["result"]={**result["result"],"affordability":estimate(body.profile,body.amount,body.term_months),
                              "simulation_amount":body.amount,"simulation_term_months":body.term_months}
            # Job IDs are hex strings; parent UUID, if any, is serialized explicitly.
            if result["parentTaskId"]:
                result["parentTaskId"]=str(result["parentTaskId"])
            conn.execute("""INSERT INTO credit_pilot_records(user_id,job_id,profile_json,result_json,created_at)
                VALUES (%s,%s,%s,%s,now()) ON CONFLICT(user_id,job_id) DO UPDATE
                SET profile_json=excluded.profile_json,result_json=excluded.result_json""",
                (owner,task,encoded(body.profile.model_dump(mode="json")),encoded(result)))
        return result

    @routes.post("/pilot/history/{task}/feedback",dependencies=writes,status_code=204)
    def pilot_feedback(task:str,body:PilotFeedback,profile=Depends(current)):
        with db.tx() as conn:
            if not conn.execute("""UPDATE credit_pilot_records SET rating=%s,outcome=%s,comment=%s
                WHERE user_id=%s AND job_id=%s RETURNING id""",
                (body.rating,body.outcome,body.comment,profile["userId"],task)).fetchone():
                raise JobError(404,"TASK_NOT_FOUND")
        return Response(status_code=204)

    @routes.delete("/pilot/history/{task}",dependencies=writes,status_code=204)
    def delete_pilot(task:str,profile=Depends(current)):
        with db.tx() as conn:
            if not conn.execute("DELETE FROM credit_pilot_records WHERE user_id=%s AND job_id=%s RETURNING id",
                                (profile["userId"],task)).fetchone():
                raise JobError(404,"TASK_NOT_FOUND")
        return Response(status_code=204)

    return routes
