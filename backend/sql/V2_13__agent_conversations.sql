\set ON_ERROR_STOP on
BEGIN;
SET LOCAL lock_timeout = '5s';
CREATE TABLE IF NOT EXISTS agent_conversations (
    id UUID PRIMARY KEY,
    owner_id BIGINT NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
    title VARCHAR(100) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS agent_conversation_history
    ON agent_conversations(owner_id, updated_at DESC, id DESC);

-- One immutable exchange per request. Task references contain IDs only.
CREATE TABLE IF NOT EXISTS agent_turns (
    id UUID PRIMARY KEY,
    conversation_id UUID NOT NULL REFERENCES agent_conversations(id) ON DELETE CASCADE,
    request_id UUID NOT NULL,
    message VARCHAR(500) NOT NULL,
    reply VARCHAR(500) NOT NULL,
    operation VARCHAR(24) NOT NULL,
    agent VARCHAR(40),
    selection UUID,
    task_ids VARCHAR(512) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    UNIQUE (conversation_id, request_id)
);
CREATE INDEX IF NOT EXISTS agent_turn_history ON agent_turns(conversation_id, created_at DESC, id DESC);
COMMIT;
