\set ON_ERROR_STOP on
BEGIN;
SET LOCAL lock_timeout = '5s';
ALTER TABLE agent_tasks
    ADD COLUMN IF NOT EXISTS available_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS idempotency_key VARCHAR(128),
    ADD COLUMN IF NOT EXISTS activity JSONB;
ALTER TABLE agent_tasks DROP CONSTRAINT IF EXISTS ck_agent_tasks_result;
ALTER TABLE agent_tasks ADD CONSTRAINT ck_agent_tasks_result CHECK (result IS NULL OR
    (jsonb_typeof(result) = 'object' AND status IN ('WAITING_FOR_USER', 'COMPLETED', 'FAILED')));
ALTER TABLE agent_task_runs
    ADD COLUMN IF NOT EXISTS worker_id UUID,
    ADD COLUMN IF NOT EXISTS lease_until TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS heartbeat_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS error_code VARCHAR(40),
    ADD COLUMN IF NOT EXISTS completion_digest VARCHAR(64);
ALTER TABLE agent_task_runs DROP CONSTRAINT IF EXISTS ck_agent_task_run_lease;
ALTER TABLE agent_task_runs ADD CONSTRAINT ck_agent_task_run_lease CHECK (
    (worker_id IS NULL AND lease_until IS NULL AND heartbeat_at IS NULL) OR
    (worker_id IS NOT NULL AND lease_until IS NOT NULL AND heartbeat_at IS NOT NULL));
UPDATE agent_tasks SET available_at = created_at WHERE available_at IS NULL AND status IN ('QUEUED', 'RUNNING');
CREATE UNIQUE INDEX IF NOT EXISTS agent_tasks_request_key_idx ON agent_tasks(user_id, agent_type, idempotency_key)
    WHERE idempotency_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS agent_tasks_ready_idx ON agent_tasks(priority DESC, available_at, created_at, id)
    WHERE status = 'QUEUED' AND available_at IS NOT NULL;
CREATE INDEX IF NOT EXISTS agent_task_runs_lease_idx ON agent_task_runs(lease_until, task_id) WHERE status = 'RUNNING';
CREATE UNIQUE INDEX IF NOT EXISTS agent_task_runs_worker_idx ON agent_task_runs(worker_id)
    WHERE status = 'RUNNING' AND worker_id IS NOT NULL;
COMMIT;
