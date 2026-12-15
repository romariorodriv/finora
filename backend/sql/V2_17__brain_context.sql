BEGIN;
SET LOCAL lock_timeout = '5s';
ALTER TABLE agent_conversations
    ADD COLUMN draft_amount numeric(12,2),
    ADD COLUMN draft_currency varchar(3),
    ADD COLUMN draft_term integer,
    ADD COLUMN draft_purpose varchar(20),
    ADD COLUMN credit_task uuid REFERENCES agent_tasks(id) ON DELETE SET NULL;
CREATE INDEX agent_conversation_credit_task ON agent_conversations(credit_task);
COMMIT;
