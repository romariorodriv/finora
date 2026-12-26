BEGIN;
CREATE TABLE pilot_counts (
    day date NOT NULL,
    product varchar(8) NOT NULL,
    utm_source varchar(48) NOT NULL,
    utm_medium varchar(48) NOT NULL,
    utm_campaign varchar(48) NOT NULL,
    utm_content varchar(48) NOT NULL,
    event varchar(40) NOT NULL,
    hits bigint NOT NULL DEFAULT 1,
    PRIMARY KEY (day,product,utm_source,utm_medium,utm_campaign,utm_content,event)
);
CREATE TABLE pilot_feedback (
    query_id uuid PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT now(),
    product varchar(8) NOT NULL,
    utm_source varchar(48) NOT NULL,
    utm_medium varchar(48) NOT NULL,
    utm_campaign varchar(48) NOT NULL,
    utm_content varchar(48) NOT NULL,
    helpful boolean NOT NULL,
    reason varchar(24),
    comment varchar(500)
);
CREATE INDEX pilot_feedback_time ON pilot_feedback(created_at);
COMMIT;
