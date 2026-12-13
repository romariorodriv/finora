BEGIN;
CREATE TABLE credit_consents (
 id uuid PRIMARY KEY,
 source_id uuid NOT NULL UNIQUE REFERENCES agent_tasks(id) ON DELETE CASCADE,
 execution uuid UNIQUE REFERENCES agent_tasks(id) ON DELETE SET NULL,
 revision bigint NOT NULL,
 scope varchar(255) NOT NULL,
 created_at timestamptz NOT NULL,
 authorized_at timestamptz,
 expires_at timestamptz NOT NULL,
 revoked_at timestamptz,
 intent_at timestamptz,
 outcome varchar(40),
 evidence varchar(100),
 resolved_at timestamptz,
 CHECK (intent_at IS NULL OR (authorized_at IS NOT NULL AND revoked_at IS NULL))
);
CREATE INDEX credit_consent_expiry ON credit_consents(expires_at);
COMMIT;
