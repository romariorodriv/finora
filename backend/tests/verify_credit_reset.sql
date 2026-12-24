\set ON_ERROR_STOP on
DO $$
BEGIN
  IF current_database() <> 'sarela_test_reset' THEN
    RAISE EXCEPTION 'Disposable test database required';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_tables WHERE schemaname = 'public') THEN
    RAISE EXCEPTION 'Empty disposable test database required';
  END IF;
END $$;
CREATE TABLE app_users(id bigint PRIMARY KEY);
INSERT INTO app_users VALUES(7);
CREATE TABLE account_sessions(id int PRIMARY KEY,user_id bigint REFERENCES app_users);
INSERT INTO account_sessions VALUES(1,7);
CREATE TABLE google_auth_flows(id int PRIMARY KEY);
INSERT INTO google_auth_flows VALUES(1);
CREATE TABLE user_feedback(id int PRIMARY KEY);
INSERT INTO user_feedback VALUES(1);
CREATE TABLE agent_tasks(id uuid PRIMARY KEY,status text,user_id bigint REFERENCES app_users);
INSERT INTO agent_tasks VALUES('00000000-0000-0000-0000-000000000001','COMPLETED',7);
CREATE TABLE agent_task_runs(id int PRIMARY KEY,task_id uuid REFERENCES agent_tasks);
CREATE TABLE agent_task_events(id int PRIMARY KEY,run_id int REFERENCES agent_task_runs);
CREATE TABLE agent_conversations(id int PRIMARY KEY,credit_task uuid REFERENCES agent_tasks);
CREATE TABLE agent_turns(id int PRIMARY KEY,conversation_id int REFERENCES agent_conversations);
CREATE TABLE credit_consents(id int PRIMARY KEY,source_id uuid REFERENCES agent_tasks,intent_at timestamptz,outcome text);
CREATE TABLE credit_application_attempts(id int PRIMARY KEY,task_id uuid REFERENCES agent_tasks,state text);
CREATE TABLE agent_memories(id int PRIMARY KEY);
CREATE TABLE agent_public_knowledge(id int PRIMARY KEY);
CREATE TABLE credit_followup(id int PRIMARY KEY);
CREATE TABLE credit_memory(id int PRIMARY KEY);
CREATE TABLE credit_pilot_records(id int PRIMARY KEY);
\set RESET_CREDIT on
\ir ../sql/reset_credit.sql
\ir ../sql/reset_credit.sql
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM app_users WHERE id=7) OR
     NOT EXISTS (SELECT 1 FROM account_sessions WHERE user_id=7) OR
     NOT EXISTS (SELECT 1 FROM google_auth_flows WHERE id=1) OR
     NOT EXISTS (SELECT 1 FROM user_feedback WHERE id=1) THEN
    RAISE EXCEPTION 'Account data lost';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_tables WHERE schemaname='public'
      AND (tablename LIKE 'agent_%' OR tablename LIKE 'credit_%')) THEN
    RAISE EXCEPTION 'Retired credit tables remain';
  END IF;
END $$;
