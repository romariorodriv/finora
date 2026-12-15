"""Account privacy and feedback against the existing user-owned schema."""
from typing import Literal
import httpx
from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from .jobs import JobError
from .security import Google


class Confirmation(BaseModel):
    confirmed: Literal[True]
    confirmationText: Literal["ELIMINAR"]


class Feedback(BaseModel):
    rating: int = Field(ge=1,le=5)
    understoodSpending: Literal["YES","PARTIALLY","NO"]
    liked: str | None = Field(default=None,max_length=1000)
    improvement: str | None = Field(default=None,max_length=1000)
    wantedFeature: str | None = Field(default=None,max_length=1000)


def blank(value):
    return value.strip() or None if value is not None else None


class Privacy:
    def __init__(self,db,settings):
        self.db=db
        self.google=Google(settings)

    @staticmethod
    def user(conn,owner):
        user=conn.execute("SELECT id,role,email,google_subject FROM app_users WHERE id=%s FOR UPDATE",
                          (owner,)).fetchone()
        if not user:
            raise JobError(401,"ACCOUNT_NOT_FOUND")
        return user

    def disconnect_locked(self,conn,owner):
        # Cancel any historic sync before removing stored tokens.
        conn.execute("""UPDATE gmail_sync_jobs SET status='CANCELLED',lease_token=NULL,lease_until=NULL,
           updated_at=now(),completed_at=now(),version=version+1 WHERE user_id=%s""",(owner,))
        rows=conn.execute("""SELECT encrypted_access_token,encrypted_refresh_token FROM gmail_connections
             WHERE user_id=%s FOR UPDATE""",(owner,)).fetchall()
        success=True
        with httpx.Client(timeout=5,follow_redirects=False,trust_env=False) as client:
            for row in rows:
                encrypted=row["encrypted_refresh_token"] or row["encrypted_access_token"]
                if not encrypted:
                    continue
                try:
                    reply=client.post("https://oauth2.googleapis.com/revoke",
                                      data={"token":self.google.decrypt(encrypted)})
                    success=success and reply.status_code==200
                except Exception:
                    success=False
        conn.execute("""UPDATE gmail_connections SET encrypted_access_token=NULL,encrypted_refresh_token=NULL,
            status='DISCONNECTED',updated_at=now() WHERE user_id=%s""",(owner,))
        # No new OAuth flow can be completed using an old browser state.
        conn.execute("DELETE FROM gmail_oauth_states WHERE user_id=%s",(owner,))
        return success

    def disconnect(self,owner):
        with self.db.tx() as conn:
            self.user(conn,owner)
            return self.disconnect_locked(conn,owner)

    def delete(self,owner):
        with self.db.tx() as conn:
            user=self.user(conn,owner)
            if user["role"]=="ADMIN":
                raise JobError(409,"ADMIN_OWNERSHIP_TRANSFER_REQUIRED")
            if conn.execute("""SELECT id FROM credit_application_attempts WHERE user_id=%s
                AND state='SENDING' AND authorized_at>now()-interval '2 minutes' LIMIT 1""",(owner,)).fetchone():
                raise JobError(409,"APPLICATION_IN_PROGRESS")
            revoked=self.disconnect_locked(conn,owner)
            # Same shared-data boundaries as Java: never delete another user's transactions/batches.
            conn.execute("""DELETE FROM admin_audit WHERE actor_id=%s
              OR batch_id IN (SELECT id FROM classification_batches WHERE actor_id=%s)
              OR batch_id IN (SELECT DISTINCT batch_id FROM classification_changes
                 WHERE transaction_id IN (SELECT id FROM transactions WHERE user_id=%s))
              OR (entity_type='TRANSACTION' AND entity_id IN (SELECT CAST(id AS VARCHAR) FROM transactions WHERE user_id=%s))
              OR (entity_type='RULE' AND entity_id IN (SELECT CAST(id AS VARCHAR) FROM classification_rules WHERE user_id=%s))""",
              (owner,owner,owner,owner,owner))
            conn.execute("DELETE FROM classification_changes WHERE transaction_id IN (SELECT id FROM transactions WHERE user_id=%s)",(owner,))
            conn.execute("DELETE FROM classification_changes WHERE batch_id IN (SELECT id FROM classification_batches WHERE actor_id=%s)",(owner,))
            conn.execute("DELETE FROM classification_batches WHERE actor_id=%s",(owner,))
            conn.execute("UPDATE classification_batches SET rule_id=NULL WHERE rule_id IN (SELECT id FROM classification_rules WHERE user_id=%s)",(owner,))
            # Static table names only. Child tables first; FK failures roll back local deletion.
            for table in ("gmail_job_items","gmail_sync_jobs","imported_messages","gmail_oauth_states","gmail_connections",
                          "credit_application_attempts","credit_followup","credit_memory","credit_pilot_records",
                          "planning_payments","planning_profiles","transactions","classification_rules","user_feedback",
                          "account_sessions","data_deletion_requests"):
                conn.execute("DELETE FROM "+table+" WHERE user_id=%s",(owner,))
            conn.execute("""DELETE FROM google_auth_flows WHERE link_user_id=%s OR google_subject=%s
                OR lower(google_email)=lower(%s)""",(owner,user["google_subject"],user["email"]))
            # Task runs, events, consents, and memories use existing ON DELETE CASCADE relationships.
            if not conn.execute("DELETE FROM app_users WHERE id=%s RETURNING id",(owner,)).fetchone():
                raise JobError(409,"ACCOUNT_DELETE_FAILED")
        return revoked


def router(db,settings,current,origin,clear_cookie,privacy=None):
    privacy=privacy if privacy is not None else Privacy(db,settings)
    routes=APIRouter(prefix="/api/v1")

    @routes.post("/feedback",dependencies=[Depends(origin)],status_code=201)
    def feedback(body:Feedback,profile=Depends(current)):
        with db.tx() as conn:
            row=conn.execute("""INSERT INTO user_feedback(user_id,rating,understood_spending,liked,improvement,wanted_feature,created_at)
                VALUES (%s,%s,%s,%s,%s,%s,now()) RETURNING *""",
                (profile["userId"],body.rating,body.understoodSpending,blank(body.liked),blank(body.improvement),blank(body.wantedFeature))).fetchone()
        return {"id":row["id"],"rating":row["rating"],"understoodSpending":row["understood_spending"],
                "liked":row["liked"],"improvement":row["improvement"],"wantedFeature":row["wanted_feature"],"createdAt":row["created_at"]}

    @routes.get("/integrations/gmail/status")
    def gmail_status(profile=Depends(current)):
        # New imports remain disabled, but self-service revocation remains available.
        return {"connected":False,"configured":False,"email":None,"status":"DISABLED","lastSyncAt":None,"initialDays":30}

    @routes.delete("/integrations/gmail",dependencies=[Depends(origin)],status_code=204)
    def disconnect(profile=Depends(current)):
        if not privacy.disconnect(profile["userId"]):
            raise JobError(502,"GMAIL_LOCAL_DISCONNECTED_EXTERNAL_REVOCATION_UNCONFIRMED")
        return Response(status_code=204)

    @routes.post("/account/deletion-request",dependencies=[Depends(origin)])
    def delete_account(body:Confirmation,response:Response,profile=Depends(current)):
        revoked=privacy.delete(profile["userId"])
        for name in ("session","gmail_flow","google_flow"):
            clear_cookie(response,name)
        message="Tu cuenta y sus datos activos se eliminaron."
        if not revoked:
            message+=" No se pudo confirmar la revocación externa de Gmail; revisa los permisos de tu cuenta Google."
        return {"status":"DELETED","message":message}

    return routes
