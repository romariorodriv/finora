BEGIN;
ALTER TABLE agent_tasks ADD COLUMN employment_cipher varchar(255),
                        ADD COLUMN employment_expiry timestamptz;
CREATE INDEX private_requirement_expiry ON agent_tasks(employment_expiry)
 WHERE employment_expiry IS NOT NULL;
COMMIT;
