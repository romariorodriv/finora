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
- Offline API contract and security tests.

## Not yet deployable

The existing Spring Boot service remains the production API and task coordinator.
This candidate does not implement worker claim/heartbeat/research/context/intent/
complete, private requirements, legacy simulation/consent contracts, credit follow-up,
account deletion, Gmail disconnect or administration contracts. No production
routing or data changes are included. Do not stop Spring Boot, point the public
domain to this candidate, or start it using production credentials for testing.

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

The Java queue and consent execution controls must be ported and exercised using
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
python -m unittest agent_service.api.test_api agent_service.api.test_applications -v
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
