-- Additive, independent of Credit. Run before enabling MoneyCambio alerts.
BEGIN;
CREATE TABLE money_alerts (
    id uuid PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
    currency varchar(3) NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
    counter varchar(3) NOT NULL CHECK (counter ~ '^[A-Z]{3}$' AND counter <> currency),
    side varchar(4) NOT NULL CHECK (side IN ('BUY','SELL')),
    condition varchar(3) NOT NULL CHECK (condition IN ('LTE','GTE')),
    target numeric(12,6) NOT NULL CHECK (target > 0 AND target <= 100000),
    channel varchar(8) NOT NULL CHECK (channel IN ('APP','EMAIL')),
    state varchar(12) NOT NULL DEFAULT 'ACTIVE' CHECK (state IN ('ACTIVE','TRIGGERED','CANCELLED','EXPIRED')),
    delivery varchar(12) NOT NULL DEFAULT 'NONE' CHECK (delivery IN ('NONE','PENDING','SENT','FAILED')),
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL DEFAULT now() + interval '30 days',
    last_checked_at timestamptz,
    triggered_at timestamptz,
    observed_rate numeric(12,6),
    company text,
    source_url text,
    observed_at timestamptz
);
CREATE INDEX money_alerts_owner ON money_alerts(user_id,created_at DESC);
CREATE INDEX money_alerts_active ON money_alerts(expires_at) WHERE state='ACTIVE';
COMMIT;
