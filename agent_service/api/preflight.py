"""Read-only schema and cutover checks; does not print secrets or user data."""
import argparse
import os
from .config import Settings
from .database import Database

REQUIRED={
    "app_users":{"id","role","email","google_subject","password_hash"},
    "account_sessions":{"token_hash","user_id","expires_at"},
    "google_auth_flows":{"state_hash","browser_hash","nonce_hash","encrypted_verifier","expires_at","version"},
    "agent_tasks":{"id","user_id","agent_type","objective","status","activity","progress","priority","version",
                   "available_at","created_at","updated_at","started_at","completed_at","result","memory_excluded",
                   "idempotency_key","parent_task_id","employment_cipher","employment_expiry"},
    "agent_task_runs":{"id","task_id","worker_id","attempt","status","lease_until","heartbeat_at","started_at",
                       "finished_at","error_code","research_revision","research_write_id","research_state","completion_digest"},
    "agent_task_events":{"task_id","run_id","event_type","created_at","status","progress"},
    "agent_public_knowledge":{"id","source_url","kind","topic","content","previous_content","previous_verified_at",
                              "verified_at","expires_at","needs_review","version"},
    "credit_application_attempts":{"id","user_id","task_id","provider","scope_id","scope","state","reference","authorized_at","completed_at"},
    "credit_consents":{"id","source_id","execution","scope","revision","intent_at","outcome","revoked_at"},
    "agent_memories":{"owner_id","scope","kind","preference_value","expires_at"},
    "credit_followup":{"id","user_id","provider","status","updated_at"},
    "credit_memory":{"user_id","income","expenses","payments","amount","term_months","purpose","updated_at"},
    "credit_pilot_records":{"id","user_id","job_id","profile_json","result_json","created_at","rating","outcome","comment"},
    "user_feedback":{"id","user_id","rating","understood_spending","liked","improvement","wanted_feature","created_at"},
    "gmail_connections":{"user_id","encrypted_access_token","encrypted_refresh_token","status","updated_at"},
    "gmail_sync_jobs":{"user_id","status","lease_token","lease_until","updated_at","completed_at","version"},
    **{table:{"user_id"} for table in ("gmail_job_items","imported_messages","gmail_oauth_states","planning_payments",
                                     "planning_profiles","transactions","classification_rules","data_deletion_requests")},
    "classification_changes":{"batch_id","transaction_id"},
    "classification_batches":{"id","actor_id","rule_id"},
    "admin_audit":{"actor_id","batch_id","entity_type","entity_id"},
}


def check(conn,drained=False):
    columns={}
    for r in conn.execute("""SELECT table_name,column_name FROM information_schema.columns
        WHERE table_schema=current_schema()""").fetchall():
        columns.setdefault(r["table_name"],set()).add(r["column_name"])
    errors=[]
    for table,required in REQUIRED.items():
        missing=required-columns.get(table,set())
        if missing:
            errors.append(table+": "+", ".join(sorted(missing)))
    if not errors and drained:
        # Do not interrupt an in-flight worker or migrate a Java replay digest.
        rows=conn.execute("""SELECT agent_type,status,count(*) AS total FROM agent_tasks
            WHERE status IN ('CREATED','QUEUED','RUNNING') AND available_at IS NOT NULL
            GROUP BY agent_type,status""").fetchall()
        for r in rows:
            errors.append("ACTIVE_TASKS "+r["agent_type"]+" "+r["status"]+": "+str(r["total"]))
        if conn.execute("""SELECT count(*) AS total FROM credit_application_attempts WHERE state='SENDING'
              AND authorized_at>now()-interval '2 minutes'""").fetchone()["total"]:
            errors.append("ACTIVE_APPLICATION_ATTEMPTS")
        if conn.execute("""SELECT count(*) AS total FROM gmail_sync_jobs WHERE status IN ('PENDING','IMPORTING')""").fetchone()["total"]:
            errors.append("ACTIVE_GMAIL_JOBS")
    return errors


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--drained",action="store_true",help="Require no active old jobs before cutover")
    args=parser.parse_args()
    settings=Settings.from_env()
    if not os.environ.get("SARELA_TASK_WORKER_KEY","").strip():
        raise SystemExit("FAIL: missing SARELA_TASK_WORKER_KEY")
    db=Database(settings)
    db.open()
    try:
        with db.tx() as conn:
            conn.execute("SET TRANSACTION READ ONLY")
            errors=check(conn,args.drained)
    finally:
        db.close()
    if errors:
        for error in errors:
            print("FAIL:",error)
        raise SystemExit(1)
    print("PASS: required columns"+(" and drained queue" if args.drained else "")+
          ". This does not prove full end-to-end compatibility.")


if __name__=="__main__":
    main()
