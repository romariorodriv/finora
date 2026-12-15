# Public Python API migration (candidate, not production)
 
Target: one Python modular backend, with one public FastAPI process and one
independently scalable specialist worker process. Existing S3/CloudFront Angular
and PostgreSQL stay unchanged. PostgreSQL remains the durable queue, avoiding
Redis/brokers at this stage. No Brain/chat or parallel product architecture.

## Implemented

- Existing PostgreSQL configuration, bounded connection pool, no schema creation.
- Existing opaque session cookies and Google sign-in contract (state, browser
  binding, PKCE, nonce, verified Google ID token, encrypted verifier, account
  linking with password proof and bounded attempts, logout).
- Owner-scoped Credit history and job create/read/cancel; original queue tables,
  owner lock, idempotency, rate limit, parent ownership and audit events.
- Public channel review and classification, automatically displayed by Angular.
- Candidate-specific application plan, explicit scope approval, durable one-shot
  send intent/history, consent field minimization and conservative response
  handling. The reviewed registry is intentionally empty; only a documented,
  reviewed partner integration may register an adapter. No discovered HTML or
  model output can enable external writes.
- Worker claim, heartbeat, loss-of-lease fencing, checkpoint writes/replay,
  bounded retries, completion replay and existing public product-term memory.
  The existing Python worker can target this API using the same internal task
  key and origin variables. Credit research only; legacy application simulation
  is intentionally not admitted.
- Credit budget, pilot history/snapshot, manual follow-up, feedback, account
  deletion, historic consent history/revocation and Gmail disconnection.
- Legacy expense classification administration is not in the Credit-only
  rollout; the Angular route is redirected. Existing records are preserved.
- Offline API contract/security tests plus opt-in PostgreSQL queue integration.

## Not yet deployable

The existing Spring Boot service remains the production API until the candidate
passes PostgreSQL and end-to-end checks. No production routing or data changes
are included. The Credit research queue is ported; real application dispatch
still requires a durable worker, a reviewed lender and integration validation.
Legacy financial dashboard/import/admin functionality remains disabled, rather
than returning fictional data. New legacy simulation approvals and optional
employment collection are disabled; previously stored history and user deletion
remain available. Do not stop Spring Boot or point the public domain to this
candidate yet.

The candidate application ledger requires the additive `application_attempts.sql`
migration on a disposable test database before integration tests. No real lender
is configured. The partner transport only accepts reviewed, fixed HTTPS endpoints
and explicitly mapped requests/responses; it does not derive a destination from
discovery or bypass a portal's access restrictions. A send intent is committed
before transmission; ambiguous outcomes are never automatically retried. A process
interruption before/after submission requires checking the result. Execution
still runs in a bounded API request, not a persistent worker queue; migrating
submission dispatch to a durable worker and validating DB concurrency are
required before general production use.

The Python queue and consent execution controls must be exercised using
a disposable PostgreSQL test database before cutover. Verify concurrent claims,
lease expiration, checkpoint replay, submission intent fencing, user isolation,
Google sign-in/linking, application consent and account deletion. Keep the
existing schema and data; no destructive migrations. Only after compatibility
and E2E tests pass should Java source, build dependencies and obsolete systemd
units be removed. Old database backups are a separate operator-managed cleanup;
this change creates none and has no backup deletion commands.

## Local contract checks

From repository root:

```bash
python -m unittest agent_service.api.test_api agent_service.api.test_applications agent_service.api.test_queue -v
```

These tests mock repositories and Google; they do not establish database or
real OAuth integration correctness. For isolated integration work, install
`agent_service/api/requirements.txt` and use test-only environment variables
`DB_URL`, `DB_USERNAME`, `DB_PASSWORD`, `FRONTEND_BASE_URL`,
`GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_LOGIN_REDIRECT_URI`,
and `TOKEN_ENCRYPTION_KEY`. Existing JDBC PostgreSQL URLs are accepted.
Only use `SARELA_INSECURE_LOCAL_COOKIES=1` for loopback HTTP development.
Run the candidate on a private test port:

```bash
uvicorn agent_service.api.main:create_app --factory --host 127.0.0.1 --port 8081 --no-access-log
```

## PostgreSQL verification and cutover preparation

Set `SARELA_TEST_DSN` to a dedicated disposable database whose name begins with
`sarela_test`. The integration tests use a uniquely named temporary schema,
not production data. The test schema is deleted afterward. For example, with
an operator-created test database and environment credentials:

```bash
python -m unittest agent_service.api.test_queue -v
```

Apply the additive application ledger SQL to the disposable integration
environment. The test suite does not use or copy the production database.
Before a production cutover, verify actual schema with the read-only command
`python -m agent_service.api.preflight` using existing service environment
variables; after stopping admission and draining workers, run it with
`--drained`. Neither command deletes or writes records.

The target services are the public FastAPI factory on loopback port 8080
and the existing Python worker (agent_service.main:app) on port 8001 with
`SARELA_TASK_BACKEND_URL=http://127.0.0.1:8080` and the same internal task key.
Keep the reverse proxy from routing /internal/ publicly. Validate actual service
unit paths and environment-file names before changing systemd. Do not remove
the live Java artifact until confirmed cutover.
