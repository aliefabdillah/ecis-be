# Implementation progress

Last updated: 2026-12-29. Source of truth: `PRD_ECIS_Backend.md` v0.1.

## Phase status

- [x] **Phase 0 — PRD and repository analysis.** Re-read PRD, docs, existing code and migrations; no
  existing Git metadata in the workspace.
- [x] **Phase 1 — Foundation.** FastAPI app factory, Pydantic v2 settings with production validation,
  sync SQLAlchemy 2 + psycopg 3 sessions (`REPEATABLE READ`), local username/password login with
  scrypt hashes and HS256 bearer tokens (replaces PRD BE-01 OIDC by product decision), active-user
  checks, capability matrix, error contract, request-ID logging, health endpoint.
- [x] **Phase 2 — Database and master data.** 21-table schema and Alembic `0001_initial` +
  `0002_hardening` + `0003_local_auth` (`users.password_hash`); tenant composite FKs, check
  constraints, append-only/finalization triggers, selection indexes; regions/industries/positions/
  levels/minimum wages/benchmarks/wage rules APIs; synthetic development seed and owner-run account
  management CLI (`scripts/manage_account.py`); least-privilege runtime role provisioning.
- [x] **Phase 3 — Company.** Company CRUD with optimistic versions, locations, append-only financial
  periods, exact Decimal metrics (zero denominators → `null`, negative profit/cash flow supported),
  compensation policies, salary grades and scoring weights with approval-reference validation.
- [x] **Phase 4 — Employee.** Employee CRUD with tenant-safe references/grade validation, unique code
  per tenant, assessments (scores, rubric, period, evidence, weights total 100) and salary history;
  weighted scoring fixture 86.85; immutable history.
- [x] **Phase 5 — Recommendation.** Authoritative DB input loading and SHA-256 input-version
  fingerprints; deterministic weighted score, verified/comparable benchmark pairs, fair-range
  intersection, approved linear placement, approved/verified wage-rule floor logic, financial capacity
  and conservative `READY`/`REVIEW_REQUIRED`/`INSUFFICIENT_DATA` statuses; source references and
  warnings. No invented official data.
- [x] **Phase 6 — Simulation and history.** Snapshot-based single and batch simulation (`data_basis =
  RECOMMENDATION_SNAPSHOT`), cumulative delta/budget warnings, proration only under approved
  `FULL_MONTHS`; no salary/budget reservation writes; idempotent generate/save, optimistic
  finalization, immutable saved snapshots, concurrent idempotency, transactional redacted audit.
- [x] **Phase 7 — QA and documentation.** Executed unit + PostgreSQL integration suite, least-privilege
  runtime role tests, migration roundtrip/`alembic check`, Ruff lint/format, `pip check`, OpenAPI
  export; Compose/Dockerfile/nginx/CI assets and documentation updated for local authentication.
  Evidence: `TEST_REPORT.md`, `REQUIREMENTS_TRACEABILITY.md`, `ARCHITECTURE.md`, `API.md`,
  `SECURITY.md`, `DEPLOYMENT.md`, `OPEN_DECISIONS.md`, `docs/openapi.json`.

## Executed evidence (2026-12-29)

- `pytest -q --cov=app --cov-report=term`: **79 passed, 1 warning** (Starlette/httpx deprecation),
  43.22 s, **96% coverage** (1820 statements, 74 missed; 54 unit + 25 integration; disposable
  PostgreSQL 17).
- `ruff check .`: all checks passed.
- `ruff format --check .`: 69 files already formatted.
- `pip check`: no broken requirements.
- `scripts/export_openapi.py`: 34 paths exported, OpenAPI 3.1, version 0.1.0.
- Compose/CI YAML parse successfully; Keycloak service/config/realm removed.

## Remaining / externally blocked

- [ ] Docker runtime validation: image build, Compose startup, local login/account CLI flow, nginx
  runtime/rate-limit behavior, backup/restore drill. Docker was not on PATH; only syntax checks were
  possible.
- [ ] Production infrastructure and approvals: local-auth production hardening (login throttling/
  lockout, MFA/SSO decision, JWT secret rotation/revocation), TLS/WAF, encryption at rest, secret
  manager, monitoring, load test against PRD targets, security review/penetration test.
- [ ] Business/legal approvals: licensed benchmarks, official wage rule interpretation, rubric/weights,
  placement/equity/capacity/proration policies, role matrix, retention/UU PDP, export priority (BE-12),
  OpenAPI frontend approval. See `OPEN_DECISIONS.md`.
