-- Manual destructive migration. Never run during app startup.
-- Stop both old services and take a verified backup first.
\set ON_ERROR_STOP on
\if :{?RESET_CREDIT}
\else
  \echo 'ERROR: explicit -v RESET_CREDIT=on required'
  \quit
\endif
\if :RESET_CREDIT
\else
  \echo 'ERROR: RESET_CREDIT must be on'
  \quit
\endif

BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

-- Hold the old admission/attempt tables locked until we finish.
-- No CASCADE: unexpected external dependencies abort the entire transaction.
DO $$
BEGIN
  IF to_regclass('public.agent_tasks') IS NOT NULL THEN
    LOCK TABLE public.agent_tasks IN ACCESS EXCLUSIVE MODE;
    IF EXISTS (SELECT 1 FROM public.agent_tasks WHERE status IN ('CREATED','QUEUED','RUNNING','WAITING_FOR_USER')) THEN
      RAISE EXCEPTION 'Retired agent has active tasks; resolve them before reset';
    END IF;
  END IF;
  IF to_regclass('public.credit_application_attempts') IS NOT NULL THEN
    LOCK TABLE public.credit_application_attempts IN ACCESS EXCLUSIVE MODE;
    IF EXISTS (SELECT 1 FROM public.credit_application_attempts WHERE state IN ('SENDING','SUBMISSION_UNCONFIRMED','WAITING_EMAIL','INCONCLUSIVE')) THEN
      RAISE EXCEPTION 'Unresolved credit application; verify outcome before reset';
    END IF;
  END IF;
  IF to_regclass('public.credit_consents') IS NOT NULL THEN
    LOCK TABLE public.credit_consents IN ACCESS EXCLUSIVE MODE;
    IF EXISTS (SELECT 1 FROM public.credit_consents WHERE intent_at IS NOT NULL AND outcome IS NULL) THEN
      RAISE EXCEPTION 'Unresolved legacy credit consent; verify outcome before reset';
    END IF;
  END IF;
END $$;

DROP TABLE IF EXISTS public.credit_application_attempts;
DROP TABLE IF EXISTS public.credit_consents;
DROP TABLE IF EXISTS public.agent_turns;
DROP TABLE IF EXISTS public.agent_conversations;
DROP TABLE IF EXISTS public.agent_task_events;
DROP TABLE IF EXISTS public.agent_task_runs;
DROP TABLE IF EXISTS public.agent_tasks;
DROP TABLE IF EXISTS public.agent_memories;
DROP TABLE IF EXISTS public.agent_public_knowledge;
DROP TABLE IF EXISTS public.credit_followup;
DROP TABLE IF EXISTS public.credit_memory;
DROP TABLE IF EXISTS public.credit_pilot_records;

COMMIT;
