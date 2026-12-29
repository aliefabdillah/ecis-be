# ECIS Backend - Employee Compensation Intelligence System

Backend MVP for explainable compensation analysis, simulation and decision recording. Source of truth:
[`PRD_ECIS_Backend.md`](PRD_ECIS_Backend.md) v0.1, with BE-01 authentication changed from OIDC to local
username/password login by product decision.

The system evaluates employee value, verified market benchmarks, approved salary bands, applicable wage
rules and company affordability. It **never changes salaries or approves compensation**; final decisions
remain human. It also never invents official wages, benchmarks or compensation rules: synthetic or
unverified references cannot produce a `READY` recommendation.

## Implemented scope (P0)

| Requirement | Summary |
|---|---|
| BE-01 Auth/RBAC | Local username/password login, scrypt password hashes, HS256 bearer tokens, `ADMIN`/`HR`/`STAKEHOLDER` capabilities, active membership checks |
| BE-02 Company CRUD | Company profile, optimistic `version`, locations, append-only financial history, Decimal metrics |
| BE-03 Master wages | Regions, industries, positions, levels, minimum wages and wage rules with date/region/sector filters |
| BE-04 Financial metrics | Exact `Decimal` calculations, `null` on zero denominators, negative profit/cash flow supported |
| BE-05 Employee CRUD | Tenant-unique employee code, tenant-safe location/grade references, versioned edits |
| BE-06 Assessment | Five 0-100 scores, rubric/period/evidence required, weights total exactly 100, scoring snapshot |
| BE-07 Benchmark | Only verified, non-synthetic, context-matched P25/P75 pairs; ambiguity is reported, never guessed |
| BE-08 Engine | Deterministic scoring, fair range intersection, approved linear placement, conservative statuses |
| BE-09 Simulation | Snapshot-based run-rate and effective-period deltas, batch cumulative impact, budget warnings, no salary writes |
| BE-10 History | Authoritative input snapshots, idempotent generate/save, optimistic finalization, immutable saved snapshots |
| BE-11 Audit | Transactional audit rows with actor, time, entity, request ID, field names, version and reason; no salary amounts |

Excluded from MVP: frontend, payroll processing, automatic salary changes/approval, trained ML, HRIS
integration, export (BE-12, P1). See [`backend/docs/ARCHITECTURE.md`](backend/docs/ARCHITECTURE.md).

## Repository layout

```text
PRD_ECIS_Backend.md            primary product requirements
docker-compose.yml             local/reference stack: PostgreSQL, migrate, API, nginx edge
.env.example                   compose secrets template (copy to .env)
deploy/                        PostgreSQL init and nginx edge config
.github/workflows/ci.yml       lint, format, tests with coverage, OpenAPI drift check
backend/
  app/
    api/v1/                    FastAPI routers
    core/                      settings, local auth and token verification, permissions, errors, request logging
    db/                        SQLAlchemy base and session factory
    engine/                    pure Decimal scoring, benchmark, wage, financial, recommendation, simulation logic
    models/                    SQLAlchemy 2 models and constraints
    repositories/              tenant-scoped data access, versioning, idempotency, audit
    schemas/                   Pydantic v2 request/response contracts
    services/                  transactional use cases
  migrations/                  Alembic revisions (0001 initial, 0002 hardening, 0003 local auth)
  scripts/                     seed, account management, runtime role provisioning, OpenAPI export
  tests/                       unit and PostgreSQL integration tests
  docs/                        architecture, API, security, deployment, decisions, traceability, test report
  docs/openapi.json            exported OpenAPI 3.1 contract (34 paths)
```

## Local setup

Prerequisites: Python 3.12-3.14 (3.13 used), PostgreSQL binaries for integration tests, or a
`TEST_DATABASE_URL` with `CREATEDB` permission.

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes -r requirements-dev.lock
```

Runtime only: `pip install --require-hashes -r requirements.lock`.

### Database and identity

```powershell
$env:DATABASE_URL = "postgresql+psycopg://ecis_owner:<password>@localhost:5432/ecis"
$env:AUTH_JWT_SECRET = "<at-least-32-byte-random-secret>"
.\.venv\Scripts\python.exe -m alembic upgrade head
# Create/grant the least-privilege runtime role (connects with DATABASE_URL as owner)
$env:RUNTIME_DB_ROLE = "ecis_app"; $env:RUNTIME_DB_PASSWORD = "<runtime-password>"
.\.venv\Scripts\python.exe scripts/provision_runtime.py
# Create the first platform administrator explicitly (interactive password prompt, no default password)
.\.venv\Scripts\python.exe scripts/manage_account.py --username admin --platform-admin
```

Then point the API at the runtime role (`DATABASE_URL=postgresql+psycopg://ecis_app:<password>@...`)
and configure `AUTH_JWT_SECRET` and optional `AUTH_TOKEN_TTL_MINUTES`. There is no authentication bypass.
Obtain a token with `POST /api/v1/auth/login` using `{ "username": "...", "password": "..." }`.

Additional accounts can be created with `scripts/manage_account.py --username <name>` or by a platform
administrator through `POST /api/v1/users`. Reset a password with
`scripts/manage_account.py --username <name> --reset-password` using the database owner connection.

Optional synthetic development fixture (only when `ENVIRONMENT=development`; never official data):

```powershell
.\.venv\Scripts\python.exe -m scripts.seed_data
```

Seeded accounts are `ecis-dev-admin`, `ecis-dev-hr`, and `ecis-dev-stakeholder` with the development-only
password `ecis-dev-password`. Never reuse these credentials outside development.

### Run the API

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

- Liveness: `GET /health` (unauthenticated). Login: `POST /api/v1/auth/login` (unauthenticated).
- All other `/api/v1/*` routes require `Authorization: Bearer <token>`.
- Interactive docs: `/docs` and `/openapi.json` in non-production only.
- Exported contract: [`backend/docs/openapi.json`](backend/docs/openapi.json).

### Configuration

Environment variables (see `backend/app/core/config.py`):

| Variable | Default | Notes |
|---|---|---|
| `ENVIRONMENT` | `development` | `development`, `test`, `production`; production enables strict validation and hides docs |
| `DATABASE_URL` | placeholder | SQLAlchemy URL; use the least-privilege runtime role for the API |
| `AUTH_JWT_SECRET` | development-only placeholder | At least 32 bytes; signs local access tokens; use a unique secret in production |
| `AUTH_TOKEN_TTL_MINUTES` | `480` | Local access-token lifetime, 1-10080 minutes |
| `CORS_ORIGINS` | `[]` | JSON list of explicit HTTP(S) origins; wildcards rejected |
| `TRUSTED_HOSTS` | `["localhost","127.0.0.1","testserver"]` | JSON list; wildcards rejected |
| `LOG_LEVEL` | `INFO` | Request logs are redacted |

## Tests and quality checks

From `backend/`:

```powershell
.\.venv\Scripts\python.exe -m pytest -q --cov=app --cov-report=term-missing
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe scripts/export_openapi.py
```

Integration tests create disposable PostgreSQL clusters/databases and never touch an existing local
database. If `PG_BIN` is unset, `initdb` on `PATH` or the newest `C:\Program Files\PostgreSQL\*\bin`
is used; alternatively set `TEST_DATABASE_URL`. Last executed evidence is in
[`backend/docs/TEST_REPORT.md`](backend/docs/TEST_REPORT.md): **79 passed, 96% coverage**.

## Docker Compose (reference/local stack)

Docker was not available on the implementation workstation, so Compose has **not** been started here;
only YAML syntax was checked. The stack uses pinned image digests:

```powershell
Copy-Item .env.example .env   # replace passwords and AUTH_JWT_SECRET
docker compose up --build -d
docker compose run --rm migrate python scripts/manage_account.py --username admin --platform-admin
```

- PostgreSQL is bound to `127.0.0.1:5433` for local tools such as Navicat; containers connect to `db:5432`.
- `migrate` one-shot service runs `alembic upgrade head` and `python scripts/provision_runtime.py`.
- API is internal only; nginx edge is exposed at `http://localhost:8081` with per-IP rate limiting.
- Log in through `POST /api/v1/auth/login`, then create the first company as that platform administrator.
  Details and production checklist: [`backend/docs/DEPLOYMENT.md`](backend/docs/DEPLOYMENT.md).

## Documentation

- [`backend/docs/ARCHITECTURE.md`](backend/docs/ARCHITECTURE.md): layers, data model, engine rules, concurrency, history guarantees.
- [`backend/docs/API.md`](backend/docs/API.md): auth, RBAC matrix, error contract, endpoint and flow guide.
- [`backend/docs/SECURITY.md`](backend/docs/SECURITY.md): authentication, isolation, least privilege, logging, residual risks.
- [`backend/docs/DEPLOYMENT.md`](backend/docs/DEPLOYMENT.md): Compose stack, production topology, backups, operations.
- [`backend/docs/OPEN_DECISIONS.md`](backend/docs/OPEN_DECISIONS.md): unresolved business/legal/infrastructure decisions and safe defaults.
- [`backend/docs/REQUIREMENTS_TRACEABILITY.md`](backend/docs/REQUIREMENTS_TRACEABILITY.md): requirement to code and test evidence.
- [`backend/docs/IMPLEMENTATION_PLAN.md`](backend/docs/IMPLEMENTATION_PLAN.md), [`IMPLEMENTATION_PROGRESS.md`](backend/docs/IMPLEMENTATION_PROGRESS.md), [`TEST_REPORT.md`](backend/docs/TEST_REPORT.md).
- [`backend/docs/openapi.json`](backend/docs/openapi.json): generated OpenAPI contract.

## Status and known limits

All P0 backend requirements (BE-01-BE-11) are implemented and covered by executed unit/integration tests.
Not yet verified or externally blocked: Docker Compose runtime startup, production local-auth hardening
(TLS, secret management, rotation, login-specific rate limits), load/performance targets,
backup/restore drill, encryption-at-rest setup, monitoring, human security review, and business/legal
approvals listed in `OPEN_DECISIONS.md`.
