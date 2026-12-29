# Test report

Executed on **2026-12-29** from `backend/` on the implementation workstation.

## Environment

| Item | Value |
|---|---|
| OS / Python | Windows, Python 3.13.3 (project targets 3.12–3.14; CI uses 3.13) |
| Database for integration tests | PostgreSQL 17 (`C:\Program Files\PostgreSQL\17\bin`), disposable clusters created per test session |
| Test dependencies | Installed from hash-pinned `requirements-dev.lock` |
| Docker | **Not installed on PATH**; container/Compose/nginx runtime tests were not run |

Integration tests create fresh databases and temporary clusters; they do not touch an existing local
database. The fixture uses `TEST_DATABASE_URL` when supplied (with `CREATEDB` rights), otherwise starts
a temporary PostgreSQL cluster using `PG_BIN`/`initdb`.

## Commands and results

| Command (from `backend/`) | Result |
|---|---|
| `.\\.venv\\Scripts\\python.exe -m pytest -q --cov=app --cov-report=term` | **79 passed**, 1 warning, 43.22 s; coverage **96%** (1820 statements, 74 missed) |
| `.\\.venv\\Scripts\\python.exe -m ruff check .` | All checks passed |
| `.\\.venv\\Scripts\\python.exe -m ruff format --check .` | 69 files already formatted |
| `.\\.venv\\Scripts\\python.exe -m pip check` | No broken requirements found |
| `.\\.venv\\Scripts\\python.exe scripts/export_openapi.py` | Exported 34 API paths to `docs/openapi.json` (OpenAPI 3.1, version 0.1.0); includes `/api/v1/auth/login` |
| Python parse of `docker-compose.yml`, `.github/workflows/ci.yml` | YAML syntax valid; Compose services `api`, `db`, `edge`, `migrate`; CI has 1 job |

The single warning is a third-party deprecation notice:
`StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead`.
It does not fail the suite; dependency upgrade is a follow-up, not required for the exercised behavior.

Test breakdown: **54 unit tests** (`tests/unit/`) and **25 integration tests**
(`tests/integration/`). Unit tests include parametrized money/score/benchmark cases and local password
hashing/token validation. Integration tests include local login, account-management CLI,
a self-contained migration roundtrip and `alembic check`, concurrent idempotency, and runtime
database-role privileges.

## Requirement-to-test evidence

| Requirement | Verified behavior and representative tests |
|---|---|
| BE-01 Auth/RBAC | Local-auth deviation from PRD OIDC (OD-14). `test_foundation.py`: scrypt password hashing/verification, HS256 token issue/verify with issuer/audience/`token_use`/expiry checks, forged/wrong-secret/invalid claim rejection, production default/placeholder JWT secret rejection, short-secret rejection, deny unknown capability. `test_api.py`: `test_local_login` (valid login, wrong password/unknown user generic `401 INVALID_CREDENTIALS`, empty password validation), `test_manage_account_cli_create_reset_and_duplicate` (owner CLI create platform admin, reset password invalidates old password), `test_authorization_and_cross_company`, `test_role_capability_matrix_and_stakeholder_decisions`, `test_user_membership_lifecycle_and_self_protection` (deactivated user API access denied and login returns generic `401 INVALID_CREDENTIALS`). `test_security.py`: least-privilege runtime role and login/API flow under that role. Cross-tenant SQL update rejected in `test_database_rejects_cross_tenant_location`. |
| BE-02 Company CRUD | `test_company_crud_and_version`: create, validation, partial update, stale version `409`, financial history append/read; `test_large_financial_values_and_negative_signals`; `test_historical_data_and_audit_are_immutable`; duplicate/conflicting period constraints. |
| BE-03 Master wages | `test_validation_evidence_requirements_and_master_filters`: synthetic cannot be `VERIFIED`, verified references reject synthetic region, wage-rule weekly-hours ordering, approved rules require reference, as-of/region/type/verification/industry/basis filters. `test_recommendation.py`: `test_unverified_wage`, `test_wage_conditions_and_components`, `test_regulatory_floor_not_overridden`. |
| BE-04 Financial metrics | `test_calculations.py`: PRD fixture (12% margin, 28.8% ratio, 800m remaining, 86.85 score), zero denominators → `null`, negative profit/cash flow, budget deficit, proration, large calculated Decimal values, rejection of floats/booleans/NaN/Infinity/overflow. `test_financial_metrics_and_history` and `test_large_financial_values_and_negative_signals` exercise API/metrics responses. |
| BE-05 Employee CRUD | `test_employee_crud_duplicate_and_tenant_reference`: tenant-unique code, foreign location rejected, stale version conflict. `test_validation_evidence_requirements_and_master_filters`: grade position/level mismatch (`INVALID_GRADE`) and foreign grade (`INVALID_REFERENCE`). `test_database_rejects_cross_tenant_location` verifies composite FK at SQL level. |
| BE-06 Assessment/scoring | `test_history_assessments_and_salary`: assessment creation/history, salary creation, period/join-date rules. `test_validation_evidence_requirements_and_master_filters`: assessment before join date rejected, blank evidence/rubric rejected. `test_calculations.py`: score range/NaN/Infinity/missing score, weights must total 100, fixture 86.85. `test_recommendation.py`: `test_identity_and_education_do_not_affect_salary`. |
| BE-07 Benchmark | `test_recommendation.py`: `test_benchmark_comparability` (basis/industry/verification/synthetic/effective date/region), `test_missing_benchmark`, `test_ambiguous_benchmark_sources_require_review`, `test_non_overlapping_ranges`, `test_deterministic_approved_recommendation` provenance/source refs. |
| BE-08 Engine | `test_recommendation.py`: deterministic approved recommendation, draft placement range without amount, missing/unapproved/ambiguous policy checks, budget preserves fair range, no automatic reduction, regulatory floor, raise constraints not double counted, zero salary supported, synthetic company cannot be `READY`, negative financial signals require review. Integration generate tests confirm authoritative DB inputs and `input_version` mismatch conflict. |
| BE-09 Simulation | `test_simulation_fixture` and `test_proration_and_deficit`; `test_simulation_is_delta_and_has_no_salary_write`; `test_batch_simulation_cumulative_budget_and_no_salary_writes` (cumulative delta/budget, duplicate scenario rejected, proration warning, no salary writes, no snapshot finalization). |
| BE-10 History/snapshots | `test_generation_idempotency_and_stale_input`, `test_concurrent_idempotency`, `test_snapshot_finalization_immutability_and_audit`, `test_historical_data_and_audit_are_immutable`; generate/save replay, conflicting request key, stale input version, versioned finalization, triggers preventing snapshot/salary/audit/benchmark update/delete. |
| BE-11 Audit | `test_snapshot_finalization_immutability_and_audit` verifies actor/entity/version/request ID and that audit metadata contains field names rather than salary values; company-scoped ADMIN-only retrieval; trigger immutability in `test_historical_data_and_audit_are_immutable`. |
| BE-12 Export | P1, intentionally deferred (no endpoint/test). |
| Migrations | `test_migrations_match_models` (`alembic check`) and `test_migration_roundtrip_empty_database` (upgrade head → downgrade base → upgrade head → check), including `0003_local_auth.py` (`users.password_hash`). Fixed constraint naming in `0002_hardening.py` is covered by downgrade. |
| Runtime DB privilege | `test_runtime_role_is_least_privilege` verifies SELECT/INSERT and allowed column UPDATEs work while DDL, DELETE, TRUNCATE, protected-column updates, `is_platform_admin` escalation and `password_hash` updates fail; `test_restricted_role_runs_api_flow` runs local login, input-version/generate/idempotent replay, simulate, idempotent save, company PATCH, financial POST and user POST through the restricted role. |
| Production settings | `test_production_rejects_default_jwt_secret`, `test_production_accepts_explicit_jwt_secret` and `test_short_jwt_secret_rejected` exercise strict JWT-secret validation and production acceptance of an explicit strong secret. |

## Not executed / outstanding verification

The following are not covered by the passing suite and remain required before production sign-off
(see `OPEN_DECISIONS.md`):

- Docker image build, `docker compose config/up`, container healthchecks, non-root runtime check, and
  Compose initialization script (`deploy/postgres/01-runtime-role.sh`).
- Compose/nginx end-to-end local login flow, including initial admin creation with
  `scripts/manage_account.py` in the `migrate` container; nginx configuration test/runtime, JSON 429
  rate-limit behavior, TLS termination and headers.
- Production local-auth hardening: login-specific brute-force throttling/lockout, MFA/SSO decision,
  JWT signing-secret rotation/revocation policy, and secret-manager integration.
- Load/performance targets (p95 CRUD <500 ms, generate <2 s at 20 concurrent users, 1,000 employees).
- Backup/restore drill and RPO/RTO measurement.
- Managed encryption at rest, secret manager integration, production monitoring/alerting.
- Independent security review/penetration test and business/legal approvals (benchmark licensing,
  wage interpretation, rubric/weights, policy approvals, retention/UU PDP).

No production-readiness claim is made for these items.
