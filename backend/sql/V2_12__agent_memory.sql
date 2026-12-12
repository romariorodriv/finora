\set ON_ERROR_STOP on
BEGIN;
SET LOCAL lock_timeout = '5s';

ALTER TABLE agent_tasks ADD COLUMN IF NOT EXISTS memory_excluded BOOLEAN NOT NULL DEFAULT FALSE;
CREATE INDEX IF NOT EXISTS agent_tasks_memory_idx
    ON agent_tasks (user_id, agent_type, created_at DESC, id DESC)
    WHERE NOT memory_excluded AND status IN ('COMPLETED', 'WAITING_FOR_USER', 'FAILED');

CREATE TABLE IF NOT EXISTS agent_memories (
    id UUID PRIMARY KEY,
    owner_id BIGINT NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
    scope VARCHAR(40) NOT NULL CHECK (scope ~ '^[a-z][a-z0-9_-]{0,39}$'),
    kind VARCHAR(24) NOT NULL CHECK (kind IN ('LANGUAGE', 'PRESENTATION', 'INTERACTION', 'GOAL')),
    preference_value VARCHAR(32) NOT NULL CHECK (
        (kind = 'LANGUAGE' AND preference_value IN ('es', 'en')) OR
        (kind = 'PRESENTATION' AND preference_value IN ('brief', 'detailed', 'table')) OR
        (kind = 'INTERACTION' AND preference_value IN ('direct', 'step_by_step')) OR
        (kind = 'GOAL' AND scope = 'shared' AND preference_value IN ('research_credit', 'organize_debt', 'build_savings'))
    ),
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL CHECK (expires_at > updated_at),
    version BIGINT NOT NULL,
    UNIQUE (owner_id, scope, kind)
);

CREATE TABLE IF NOT EXISTS agent_public_knowledge (
    id UUID PRIMARY KEY,
    source_url VARCHAR(512) NOT NULL CHECK (source_url LIKE 'https://%'),
    topic VARCHAR(16) NOT NULL CHECK (topic IN ('general', 'personal', 'vehicle', 'business', 'debt', 'housing', 'card')),
    kind VARCHAR(24) NOT NULL CHECK (kind IN ('PRODUCT_TERMS', 'FORM', 'ROUTE')),
    content JSONB NOT NULL CHECK (jsonb_typeof(content) = 'object'),
    previous_content JSONB CHECK (previous_content IS NULL OR jsonb_typeof(previous_content) = 'object'),
    previous_verified_at TIMESTAMPTZ,
    verified_at TIMESTAMPTZ NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL CHECK (expires_at > verified_at),
    needs_review BOOLEAN NOT NULL DEFAULT FALSE,
    version BIGINT NOT NULL,
    UNIQUE (source_url, kind),
    CHECK ((previous_content IS NULL) = (previous_verified_at IS NULL))
);
CREATE INDEX IF NOT EXISTS agent_public_knowledge_context_idx
    ON agent_public_knowledge (topic, kind, verified_at DESC, id);
CREATE INDEX IF NOT EXISTS agent_public_knowledge_expiry_idx ON agent_public_knowledge (expires_at, id);

COMMIT;
