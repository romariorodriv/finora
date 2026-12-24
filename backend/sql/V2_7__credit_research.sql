-- Additive. Apply once before enabling SARELA_CREDIT_METRICS.
BEGIN;
CREATE TABLE credit_research (
    id uuid PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
    agent text NOT NULL DEFAULT 'credit',
    status varchar(64) NOT NULL,
    results integer NOT NULL CHECK (results >= 0),
    elapsed_ms integer NOT NULL CHECK (elapsed_ms >= 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    helpful boolean,
    reason varchar(24),
    comment varchar(500),
    rated_at timestamptz,
    CHECK ((helpful IS NULL) = (rated_at IS NULL))
);
CREATE INDEX credit_research_owner ON credit_research(user_id,created_at);
CREATE INDEX credit_research_time ON credit_research(created_at);
CREATE TABLE product_event_counts (
    day date NOT NULL,
    event varchar(40) NOT NULL,
    hits bigint NOT NULL DEFAULT 1,
    PRIMARY KEY (day,event)
);
COMMIT;
