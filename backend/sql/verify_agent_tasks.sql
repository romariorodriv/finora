-- Local test only. Run against an empty disposable PostgreSQL database.
\set ON_ERROR_STOP on
CREATE TABLE app_users (id BIGINT PRIMARY KEY);
\ir V2_9__agent_tasks.sql
\ir V2_9__agent_tasks.sql

INSERT INTO app_users VALUES (1), (2);
INSERT INTO agent_tasks (id, user_id, agent_type, objective, status, priority, progress, created_at,
                         updated_at, started_at, version)
VALUES ('00000000-0000-4000-8000-000000000001', 1, 'credit', '{"amount":1000}', 'RUNNING', 0, 30, now(), now(), now(), 0),
       ('00000000-0000-4000-8000-000000000002', 2, 'debt', '{"amount":500}', 'CREATED', 0, 0, now(), now(), NULL, 0);
INSERT INTO agent_tasks (id, user_id, agent_type, objective, status, priority, progress, created_at,
                         updated_at, parent_task_id, version)
VALUES ('00000000-0000-4000-8000-000000000003', 1, 'credit', '{"amount":100}', 'CREATED', 0, 0, now(),
        now(), '00000000-0000-4000-8000-000000000001', 0);
INSERT INTO agent_task_runs (id, task_id, attempt, status, started_at)
VALUES ('00000000-0000-4000-8000-000000000004', '00000000-0000-4000-8000-000000000001', 1, 'RUNNING', now());
INSERT INTO agent_task_events (task_id, run_id, event_type, status, progress, created_at)
VALUES ('00000000-0000-4000-8000-000000000001', '00000000-0000-4000-8000-000000000004',
        'PROGRESS_UPDATED', 'RUNNING', 30, now());

DO $$
DECLARE
    own_task constant UUID := '00000000-0000-4000-8000-000000000001';
    other_task constant UUID := '00000000-0000-4000-8000-000000000002';
    run constant UUID := '00000000-0000-4000-8000-000000000004';
BEGIN
    BEGIN
        UPDATE agent_tasks SET parent_task_id = own_task WHERE id = other_task;
        SET CONSTRAINTS fk_agent_tasks_parent_owner IMMEDIATE;
        RAISE EXCEPTION 'Cross-owner task relation was accepted';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;
    BEGIN
        UPDATE agent_tasks SET user_id = 99 WHERE id = other_task;
        RAISE EXCEPTION 'Missing task owner was accepted';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;
    BEGIN
        INSERT INTO agent_task_events (task_id, run_id, event_type, status, progress, created_at)
        VALUES (other_task, run, 'PROGRESS_UPDATED', 'RUNNING', 30, now());
        RAISE EXCEPTION 'Event linked to a run from another task was accepted';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;
    BEGIN
        INSERT INTO agent_task_runs (id, task_id, attempt, status, started_at)
        VALUES ('00000000-0000-4000-8000-000000000005', own_task, 2, 'RUNNING', now());
        RAISE EXCEPTION 'A second active attempt was accepted';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;
    BEGIN
        UPDATE agent_tasks SET objective = '[]'::jsonb WHERE id = own_task;
        RAISE EXCEPTION 'Invalid objective shape was accepted';
    EXCEPTION WHEN check_violation THEN NULL;
    END;
END $$;

DELETE FROM app_users WHERE id = 1;
DO $$ BEGIN
    IF (SELECT count(*) FROM agent_tasks) <> 1
       OR NOT EXISTS (SELECT 1 FROM agent_tasks WHERE user_id = 2)
       OR EXISTS (SELECT 1 FROM agent_task_runs)
       OR EXISTS (SELECT 1 FROM agent_task_events) THEN
        RAISE EXCEPTION 'Account cascade deleted unrelated data or retained private data';
    END IF;
END $$;
