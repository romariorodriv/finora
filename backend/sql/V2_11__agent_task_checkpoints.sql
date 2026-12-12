\set ON_ERROR_STOP on
BEGIN;
SET LOCAL lock_timeout = '5s';

ALTER TABLE agent_task_runs
    ADD COLUMN IF NOT EXISTS research_state JSONB
        CHECK (research_state IS NULL OR jsonb_typeof(research_state) = 'object'),
    ADD COLUMN IF NOT EXISTS research_revision INTEGER NOT NULL DEFAULT 0 CHECK (research_revision >= 0),
    ADD COLUMN IF NOT EXISTS research_write_id UUID;

COMMIT;
