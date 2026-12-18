"""Read-only schema and cutover checks; does not print secrets or user data."""
from .config import Settings
from .database import Database

REQUIRED={
    "app_users":{"id","role","email","google_subject","password_hash"},
    "account_sessions":{"token_hash","user_id","expires_at"},
    "google_auth_flows":{"state_hash","browser_hash","nonce_hash","encrypted_verifier","expires_at","version"},
    "user_feedback":{"id","user_id","rating","understood_spending","liked","improvement","wanted_feature","created_at"},
    "gmail_connections":{"user_id","encrypted_access_token","encrypted_refresh_token","status","updated_at"},
    "gmail_sync_jobs":{"user_id","status","lease_token","lease_until","updated_at","completed_at","version"},
    **{table:{"user_id"} for table in ("gmail_job_items","imported_messages","gmail_oauth_states","planning_payments",
                                     "planning_profiles","transactions","classification_rules","data_deletion_requests")},
    "classification_changes":{"batch_id","transaction_id"},
    "classification_batches":{"id","actor_id","rule_id"},
    "admin_audit":{"actor_id","batch_id","entity_type","entity_id"},
}


def check(conn):
    columns={}
    for r in conn.execute("""SELECT table_name,column_name FROM information_schema.columns
        WHERE table_schema=current_schema()""").fetchall():
        columns.setdefault(r["table_name"],set()).add(r["column_name"])
    errors=[]
    for table,required in REQUIRED.items():
        missing=required-columns.get(table,set())
        if missing:
            errors.append(table+": "+", ".join(sorted(missing)))
    return errors


def main():
    settings=Settings.from_env()
    db=Database(settings)
    db.open()
    try:
        with db.tx() as conn:
            conn.execute("SET TRANSACTION READ ONLY")
            errors=check(conn)
    finally:
        db.close()
    if errors:
        for error in errors:
            print("FAIL:",error)
        raise SystemExit(1)
    print("PASS: preserved account and privacy columns")


if __name__=="__main__":
    main()
