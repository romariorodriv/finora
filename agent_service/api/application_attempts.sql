-- Additive migration for candidate Python API. Apply to a disposable test DB first.
-- No personal data values or raw lender responses are retained in this ledger.
BEGIN;
CREATE TABLE IF NOT EXISTS credit_application_attempts (
  id uuid PRIMARY KEY,
  task_id uuid NOT NULL REFERENCES agent_tasks(id) ON DELETE CASCADE,
  user_id bigint NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
  provider varchar(120) NOT NULL,
  scope_id char(64) NOT NULL,
  scope jsonb NOT NULL,
  state varchar(32) NOT NULL CHECK (state IN
    ('SENDING','SUBMISSION_UNCONFIRMED','OFFER_AVAILABLE','PREQUALIFIED','NO_OFFER','WAITING_EMAIL','MORE_DATA','USER_ACTION_REQUIRED','INCONCLUSIVE')),
  reference varchar(120),
  authorized_at timestamptz NOT NULL DEFAULT now(),
  completed_at timestamptz,
  UNIQUE(task_id, provider)
);
CREATE INDEX IF NOT EXISTS credit_app_attempts_owner_time ON credit_application_attempts(user_id,authorized_at);
COMMIT;
