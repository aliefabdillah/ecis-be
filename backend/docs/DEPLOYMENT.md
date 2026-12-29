# Deployment and operations

> **Execution status:** Docker was not installed on the implementation workstation. The Compose stack,
> nginx configuration and container image have **not been started or runtime-tested** here. YAML
> syntax was parsed successfully and image tags/digests were resolved from the registries at authoring
> time. Run the validation checklist below before relying on them.

## Local/reference stack (`docker-compose.yml`)

Services (all images pinned by tag and digest):

| Service | Role | Exposure |
|---|---|---|
| `db` | PostgreSQL `17.12-trixie`; data volume `postgres_data`; init script creates the restricted runtime login | host `127.0.0.1:5433`, container `db:5432` |
| `migrate` | One-shot: `alembic upgrade head && python scripts/provision_runtime.py` using owner credentials | none |
| `api` | FastAPI/uvicorn from `backend/Dockerfile`, non-root UID 10001, connects as restricted runtime role | internal `api:8000` only |
| `edge` | nginx `stable-alpine`, per-IP rate limit (10 r/s, burst 30) and JSON 429 | host `8081 -> 80` |

### Start and bootstrap

```bash
cp .env.example .env    # replace both DB passwords and AUTH_JWT_SECRET; use URL-safe DB passwords
docker compose up --build -d
docker compose ps
curl http://localhost:8081/health
```

1. Create the first local platform administrator using a one-off migration container (owner database
   credentials, interactive password prompt, no default admin exists):
   ```bash
   docker compose run --rm migrate python scripts/manage_account.py --username admin --platform-admin
   ```
2. Obtain a local bearer token:
   ```bash
   TOKEN=$(curl -s -X POST http://localhost:8081/api/v1/auth/login \
     -H "Content-Type: application/json" \
     -d '{"username":"admin","password":"<password>"}' | jq -r .access_token)
   ```
3. Call `POST /api/v1/companies` and `POST /api/v1/users` with the bearer token to create the first
   company and additional local accounts. Add `ADMIN`/`HR`/`STAKEHOLDER` memberships per company.
   Reset a password later with
   `docker compose run --rm migrate python scripts/manage_account.py --username <name> --reset-password`.
4. Optional synthetic demo fixture (development environment only):
   ```bash
   docker compose run --rm -e DATABASE_URL="postgresql+psycopg://${POSTGRES_USER}:${POSTGRES_PASSWORD}@db:5432/${POSTGRES_DB}" \
     migrate python -m scripts.seed_data
   ```
   Seeded local accounts are `ecis-dev-admin`, `ecis-dev-hr` and `ecis-dev-stakeholder` with the
   development-only password `ecis-dev-password`; never reuse them outside development. Synthetic data
   never produces a `READY` recommendation. If reusing a development volume created before local auth,
   recreate the volume (`docker compose down -v`) or create real local accounts with
   `manage_account.py`; existing seeded OIDC identities are not converted automatically.

Tear down with `docker compose down` (add `-v` only if you intentionally want to delete the database
volume). The Compose stack is intended for a trusted development host; never expose it as-is.

### Why the passwords must be URL-safe

`docker-compose.yml` embeds `POSTGRES_PASSWORD`, `RUNTIME_DB_PASSWORD` and the database name directly
in `DATABASE_URL`. Characters such as `@`, `:`, `/`, `#`, `?`, `%` will break URL parsing unless
percent-encoded. Use letters, digits, `-` and `_` for the Compose path, or rewrite the connection URL
to pass credentials separately in a production secret configuration.

### Runtime role initialization

- On first database initialization, `deploy/postgres/01-runtime-role.sh` creates the login named by
  `RUNTIME_DB_ROLE` with `RUNTIME_DB_PASSWORD`. PostgreSQL only runs init scripts on an empty data
  directory.
- The `migrate` service then applies migrations and runs `scripts/provision_runtime.py`, which is
  idempotent: it updates the password when provided and reapplies least-privilege grants to existing
  tables. Run this script after every future migration that changes tables or mutable columns; update
  `MUTABLE_COLUMNS`/`APPEND_ONLY` lists in the script for any new table.
- The API uses only the runtime role; it cannot run migrations, delete rows, or alter protected
  columns. See `SECURITY.md`.

## Production topology and configuration

Reference topology:

```text
Internet -> TLS reverse proxy / WAF (HTTPS) -> ECIS API replicas -> managed PostgreSQL 17
```

- Run `migrate` (owner credentials) as a separate deployment job before rolling API replicas. Never
  give owner credentials to the API.
- Set `ENVIRONMENT=production`. Startup validation rejects short/placeholder `AUTH_JWT_SECRET`,
  non-HTTPS or localhost browser origins, wildcard CORS/trusted hosts, and placeholder DB credentials;
  `/docs` and `/openapi.json` are disabled.
- Terminate TLS at the proxy and forward only expected hosts. Set `TRUSTED_HOSTS` to the real API
  hostname(s) and `CORS_ORIGINS` to explicit frontend origins. The reference nginx config sends
  `X-Forwarded-Proto`; uvicorn must be run with appropriate proxy headers and a restricted
  `--forwarded-allow-ips` for the real proxy address (the Compose command uses `*`, which is only
  acceptable on an isolated internal network).
- Configure local authentication: set a unique random `AUTH_JWT_SECRET` (at least 32 bytes) and a short
  `AUTH_TOKEN_TTL_MINUTES` appropriate to the deployment. Provision the first platform administrator
  with `scripts/manage_account.py --username <name> --platform-admin` as a controlled operational step
  using the owner connection; then provision regular accounts through `POST /users` and memberships.
  Tokens are stateless: rotating the secret invalidates all tokens, while password reset does not
  revoke existing tokens until expiry (deactivate the user to cut off access immediately). Plan
  login-specific brute-force throttling/lockout at the edge or app before production.
- Store secrets in a secret manager/orchestrator, not in source control or a plaintext `.env`.
  Encrypt database storage, backups and snapshots at rest with a managed KMS key. Set up TLS
  certificates and renewal/HSTS at the edge.
- Enable database backups/PITR, monitoring and log shipping as described below. Use a load balancer
  that preserves the client IP if per-IP rate limiting is moved in front of the API.
- Resolve the business/legal items in `OPEN_DECISIONS.md` before storing real employee data.

## Backups, restore and retention

PRD targets (daily backup, RPO 24 hours, RTO 4 hours) are **proposals requiring approval**; no
restore drill has been performed. Choose managed PITR/WAL archiving where available, or a scheduled
`pg_dump` custom-format backup plus periodic restore tests. Encrypt and restrict backups; treat them
as containing personal and compensation data.

Example logical backup with the Compose stack (run from a POSIX shell, or use a container volume path
on Windows so binary dump output is not mangled by shell redirection):

```bash
docker compose exec -T db pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc -f - > "ecis-$(date +%F).dump"
docker compose exec -T db pg_dumpall -U "$POSTGRES_USER" --globals-only > "ecis-globals-$(date +%F).sql"
```

Restore drill runbook (restore into a **new** database, never over the live database):

1. Provision a fresh PostgreSQL instance/database with the owner role. Recreate login roles/globals
   from the globals dump or the deployment automation (do not restore over existing cluster roles
   blindly); keep `pg_hba`/TLS settings under infrastructure control.
2. Restore the database: `pg_restore --no-owner --role=<owner> -d <target_db> <backup.dump>` (or
   recover to a chosen point in time with managed PITR).
3. Run `alembic current` using the owner URL; it must show the expected head revision. If restoring
   an older backup, plan a forward migration and verify `alembic check`.
4. Run `python scripts/provision_runtime.py` to confirm runtime login/grants on the restored schema.
   Rotate the runtime password if the backup may have exposed credentials.
5. Start an API instance pointed at the restored DB with the same `AUTH_JWT_SECRET` (or run read-only
   smoke tests): `GET /health`, local login, authenticated `GET /auth/me`, company/employee/
   recommendation reads, and a transaction-free generate/simulate check on test data. Verify row
   counts for companies, employees, assessments, salaries, recommendations, audit logs and the latest
   `alembic_version`. Existing local password hashes and local accounts are restored with the backup.
6. Record achieved RPO/RTO and resolve discrepancies before switching production traffic. Never point
   production at a restored copy without a deliberate cutover plan.

Because history tables are append-only, a partial record correction is not an in-place SQL update.
Plan corrections through a new effective-dated row or an approved owner procedure and audit it. Data
retention/deletion timelines under UU PDP are unresolved (`OPEN_DECISIONS.md`); do not delete audit or
history rows ad hoc.

## Migrations and upgrades

- Schema revisions: `0001_initial` (21 tables, constraints, triggers), `0002_hardening` (extra
  checks, selection indexes, `is_platform_admin` default), and `0003_local_auth` (nullable
  `users.password_hash`). Existing non-local identities remain in the table but cannot use local
  login; provision local accounts with `scripts/manage_account.py` or `POST /users`.
- Automated integration tests run `alembic check` against models and perform a downgrade-to-base /
  upgrade-to-head / check roundtrip on an empty disposable database. That does **not** prove downgrade
  safety on populated production data; prefer forward migrations and a tested backup. A downgrade can
  drop columns/indexes/constraints and should be treated as a controlled recovery operation.
- Deploy sequence: backup -> run `alembic upgrade head` as owner -> run runtime provisioning -> deploy
  API replicas -> smoke tests. Keep `migrate` as a separate one-shot job in orchestration.

## Monitoring and logging

- The API writes key=value request logs to stdout: request ID, method, route template, status code,
  duration in ms. Failures log exception type and stack frame locations, not messages or payloads.
  Do not enable request-body or SQL-parameter logging in production.
- Ship container logs to a central store with access control and retention. The API exposes no
  Prometheus metrics endpoint; derive error rate, latency, 429 rate and availability from access logs
  and the load balancer, and alert on 5xx/latency/DB connectivity/disk/backup failures. Never add
  salary amounts, tokens, or personal data to telemetry.
- `GET /health` is a liveness check only; it does not verify database reachability. Add synthetic
  checks that exercise an authenticated read and database access without writing data.
- Correlate client requests with `X-Request-ID`; the edge overwrites it with an nginx-generated ID,
  and the API echoes/returns its accepted request ID in responses and logs.

## Validation checklist (required after Docker is available)

```bash
docker compose config
docker compose build
docker compose up -d
curl -fsS http://localhost:8081/health
docker compose ps
docker compose logs migrate api edge
```

Then verify: initial admin creation with `manage_account.py`; local login token accepted by
`/auth/me`; company/user/membership creation; a complete generate/simulate/save flow through the edge
with a local token; rate limit returns JSON `429 RATE_LIMITED`; runtime role cannot run DDL/DELETE or
alter `password_hash`; API restarts do not require re-migrating; backup and restore drill into a fresh
database. Record results here or in `TEST_REPORT.md`. These checks are currently **outstanding**.
