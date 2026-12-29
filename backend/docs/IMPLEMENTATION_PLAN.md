# Implementation plan

Source: root `PRD_ECIS_Backend.md` v0.1, reviewed in full.

| Phase | Scope | Status | Primary evidence |
|---|---|---|---|
| 0 | PRD/repository analysis and gap review | Complete | `IMPLEMENTATION_PROGRESS.md`; existing modules/migrations inspected without re-initializing the project |
| 1 | Foundation: FastAPI, Pydantic settings, PostgreSQL sessions, local username/password login + HS256 bearer verification (OIDC replaced by product decision), RBAC, errors, request IDs, tests | Complete | `app/main.py`, `app/core/*`, `app/db/*`; `tests/unit/test_foundation.py` |
| 2 | Database/master data: tenant-safe schema, Alembic `0001`/`0002`/`0003`, historical versions, reference data, synthetic development seed, account management CLI, runtime role provisioning | Complete (runtime role grants and account CLI verified; Compose init script not executed) | `app/models/entities.py`, `migrations/`, `app/api/v1/master_data.py`, `scripts/seed_data.py`, `scripts/manage_account.py`, `scripts/provision_runtime.py`; `tests/integration/test_database.py`, `test_security.py` |
| 3 | Company: profiles, locations, financial history, metrics, policies, grades, weights | Complete | `app/api/v1/companies.py`, `app/services/catalog.py`, `app/engine/financial_analysis.py`; company/metrics integration tests |
| 4 | Employee: profiles, assessments, salary history, weighted scoring | Complete | `app/api/v1/employees.py`, `app/engine/employee_scoring.py`; employee/assessment/salary tests |
| 5 | Recommendation: authoritative inputs, fingerprint, benchmark/grade/wage validation, deterministic engine and statuses | Complete | `app/services/recommendations.py`, `app/engine/*`; `tests/unit/test_recommendation.py` |
| 6 | Simulation/history: snapshot single/batch simulation, proration, idempotency, immutable snapshots, transactional audit | Complete | `app/engine/simulation.py`, `app/services/recommendations.py`, `app/repositories/store.py`; simulation/finalization/concurrency tests |
| 7 | QA and handoff: PostgreSQL integration tests, Ruff, migrations, OpenAPI export, Docker/Compose/CI assets, documentation | Code/assets/docs complete; Docker runtime and external approvals outstanding | `TEST_REPORT.md`, `docs/openapi.json`, `docker-compose.yml`, `.github/workflows/ci.yml`, `README.md`, `docs/*.md` |

Each phase was verified before dependent work was treated as complete. All business approvals and
externally blocked checks are recorded in `OPEN_DECISIONS.md` and `TEST_REPORT.md`. No production
`READY` recommendation can use synthetic/unverified references.

The pre-implementation analysis from the workstation is retained in
`C:\Users\Admin\.opencode\plan\ECIS_Backend_Implementation_Plan.md`; the repository's architecture,
API, decisions, traceability and reports are the portable handoff.

## Final verification commands

Run from `backend/` with the project virtual environment:

```powershell
.\.venv\Scripts\python.exe -m pytest -q --cov=app --cov-report=term-missing
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe scripts/export_openapi.py
```

Latest executed result (2026-12-29): 79 passed, 1 third-party deprecation warning, 96% coverage.
Docker/Compose runtime validation remains blocked until Docker is available. BE-01 uses local
username/password authentication instead of the PRD's original OIDC requirement (see
`OPEN_DECISIONS.md` OD-14).
