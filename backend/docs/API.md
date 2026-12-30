# API guide

The machine-readable contract is [`openapi.json`](openapi.json) (OpenAPI 3.1, 34 paths). Regenerate it
with `python scripts/export_openapi.py`; CI fails if the committed file drifts.

## Conventions

- Base prefix `/api/v1`; JSON bodies; UTF-8; UUID identifiers.
- **Authentication:** obtain a bearer token from `POST /api/v1/auth/login` with `{username, password}`
  and send `Authorization: Bearer <access token>` on all other `/api/v1` routes. Tokens are HS256
  JWTs with issuer `local`, audience `ecis-api`, a `token_use=access` marker, and `iat`/`exp` claims;
  lifetime defaults to 480 minutes (`AUTH_TOKEN_TTL_MINUTES`). `GET /health` and the login endpoint are
  the only unauthenticated endpoints. Identity is matched to `users` by `(iss, sub)` (local username);
  tokens for unknown or inactive users receive `403 IDENTITY_NOT_PROVISIONED`. Invalid credentials,
  unknown usernames and inactive accounts all return the same `401 INVALID_CREDENTIALS`.
- **Account provisioning:** the first platform administrator is created out-of-band with
  `scripts/manage_account.py --username <name> --platform-admin` (interactive password prompt, no
  default password). A platform administrator can create regular local accounts with `POST /users`;
  passwords are stored only as scrypt hashes and never returned. Password reset is an owner-only CLI
  operation (`scripts/manage_account.py --username <name> --reset-password`).
- **Money and scores:** send money as decimal strings (floating-point JSON numbers are rejected);
  responses serialize all money values as decimal strings with 2 fraction digits. Scores use up to 4
  decimals. Unavailable values are `null`.
- **Dates:** ISO 8601 `YYYY-MM-DD`; timestamps UTC with timezone.
- **Pagination:** `limit` 1–200 (default 50) and `offset` ≥ 0; list responses are
  `{items, total, limit, offset}`, ordered newest first.
- **Optimistic concurrency:** PATCH company/employee, membership PATCH and recommendation save require
  the current `version`; mismatch → `409 VERSION_CONFLICT`.
- **Idempotency:** `Idempotency-Key` header (1–100 chars `[A-Za-z0-9_.:-]`) is required on generate and
  save. Replaying the same key and identical body returns the stored response; the same key with a
  different body returns `409 IDEMPOTENCY_CONFLICT`.
- Unknown request fields are rejected (`extra="forbid"`). CORS allows `Authorization`, `Content-Type`,
  `Idempotency-Key`, `X-Request-ID`; `X-Request-ID` is echoed (invalid supplied values are replaced).

## Error contract

```json
{
  "code": "VALIDATION_ERROR",
  "message": "Invalid request",
  "field_errors": [{"field": "body.performance", "message": "...", "type": "..."}],
  "request_id": "3f6c..."
}
```

| HTTP | Typical codes |
|---|---|
| 401 | `AUTHENTICATION_REQUIRED`, `INVALID_TOKEN`, `INVALID_CREDENTIALS` |
| 403 | `FORBIDDEN`, `IDENTITY_NOT_PROVISIONED` |
| 404 | `NOT_FOUND` (also used when a company is outside the actor's memberships) |
| 409 | `VERSION_CONFLICT`, `DATA_CONFLICT`, `IDEMPOTENCY_CONFLICT`, `INPUT_VERSION_CONFLICT`, `ALREADY_FINALIZED`, `AMBIGUOUS_PERIOD`, `SELF_DEACTIVATION`, `SELF_DEMOTION`, `SELF_DELETION`, `LAST_COMPANY_ADMIN`, `TRANSACTION_RETRY` |
| 422 | `VALIDATION_ERROR`, `INVALID_UPDATE`, `INVALID_REFERENCE`, `INVALID_GRADE`, `INVALID_REGION`, `INVALID_PERIOD`, `INVALID_ASSESSMENT`, `SYNTHETIC_REFERENCE`, `INSUFFICIENT_DATA`, `PAYROLL_INCLUSION_UNCONFIRMED`, `INVALID_SCENARIO`, `INCOMPATIBLE_SCENARIOS`, `DUPLICATE_EMPLOYEE` |
| 429 | `RATE_LIMITED` (nginx edge, same JSON shape) |
| 500 | `INTERNAL_ERROR` (no internal details leaked) |
| 503 | `DATABASE_UNAVAILABLE` |

## Roles and capabilities

Roles come from active `memberships` rows and are evaluated per company. Platform administration uses
separate `users.is_platform_admin` and `users.is_platform_superadmin` flags, not tenant roles.

| Capability | ADMIN | HR | STAKEHOLDER | Used by |
|---|---|---|---|---|
| `read` | yes | yes | yes | Company/employee/history GETs, recommendation list/detail, metrics, master GETs |
| `write` | yes | yes | no | Company PATCH, locations/financials POST, employee POST/PATCH, assessment/salary POST |
| `analyze` | yes | yes | no | `recommendations/input-version`, `recommendations/generate` |
| `simulate` | yes | yes | yes | `recommendations/simulate`, `recommendations/simulate-batch` |
| `save` | yes | yes | yes | `recommendations/{id}/save` |
| `manage` | yes | no | no | Memberships GET/POST/PATCH, audit-log GET, policies/grades/scoring-weights POST |
| platform admin | flag | flag | flag | `POST/PATCH /users` |
| platform superadmin | flag | flag | flag | `POST/DELETE /companies`, `GET/DELETE /users` |
| platform superadmin | flag | flag | flag | all master-data POSTs |

## Endpoints

### Identity, access and audit

| Method & path | Capability | Notes |
|---|---|---|
| `POST /auth/login` | unauthenticated | `{username, password}` → `{access_token, token_type, expires_in}`; generic `401 INVALID_CREDENTIALS` on failure |
| `GET /auth/me` | authenticated | Current user and all memberships |
| `POST /users` | platform admin | Create local account `{username, password}` (password 12–1024 characters); `is_platform_admin` defaults false and is not settable through the API |
| `DELETE /users/{user_id}` | platform superadmin | Soft-deactivate the account and its memberships; self-delete → `409 SELF_DELETION` |
| `PATCH /users/{user_id}` | platform admin | Activate/deactivate; self-deactivation → `409 SELF_DEACTIVATION` |
| `GET /companies/{id}/memberships` | manage | List memberships |
| `POST /companies/{id}/memberships` | manage | Add active membership (`ADMIN`/`HR`/`STAKEHOLDER`); duplicate → 409 |
| `PATCH /companies/{id}/memberships/{membership_id}` | manage | `{version, role, active}`; self-demotion/deactivation → `409 SELF_DEMOTION` |
| `DELETE /companies/{id}/memberships/{membership_id}` | manage | Soft-deactivate the membership; deleting the last active `ADMIN` → `409 LAST_COMPANY_ADMIN` |
| `GET /companies/{id}/audit-logs` | manage | Redacted audit metadata, newest first |

### Companies and compensation configuration

| Method & path | Capability | Notes |
|---|---|---|
| `GET /companies` | authenticated | Only companies with an active membership; optional `company_id` (non-member → 404) |
| `POST /companies` | platform superadmin | Creates the company and an `ADMIN` membership for the selected `admin_user_id`; the superadmin is not connected automatically |
| `GET /companies/{id}` | read | Current profile and `version` |
| `PATCH /companies/{id}` | write | Partial update merged/validated against creation schema; increments `version` |
| `DELETE /companies/{id}` | platform superadmin | Soft-deactivates the company and all memberships; tenant data and audit history are retained |
| `GET/POST /companies/{id}/locations` | read / write | Province must be a province; city must belong to it |
| `GET/POST/PATCH/DELETE /companies/{id}/financials` | read / write / delete | Financial periods; non-negative revenue, payroll, budget, operating cost and committed raises; profit, cash flow and growth may be negative |
| `GET /companies/{id}/metrics` | read | `as_of_date` or explicit `financial_period_id`; see Financial metrics below |
| `GET/POST /companies/{id}/compensation-policies` | read / manage | Effective-dated; approved flags/placement/proration require `approval_reference` |
| `GET/POST /companies/{id}/salary-grades` | read / manage | `minimum ≤ midpoint ≤ maximum`; `approved` requires `approval_reference` |
| `GET/POST /companies/{id}/scoring-weights` | read / manage | Five weights total exactly 100; `APPROVED` requires `approval_reference` |

`GET /companies/{id}/metrics` returns `annualized_payroll`, `net_profit_margin`,
`payroll_to_revenue_ratio`, `revenue_per_employee`, `profit_per_employee`,
`remaining_payroll_budget`, `company_id`, `financial_period_id`, `basis`. Zero denominators yield
`null`; no covering period → 404; multiple covering periods without `financial_period_id` → 409.

### Master data

Reads require any authenticated user. Global master-data writes require `is_platform_superadmin`.

| Path | Filters (GET) |
|---|---|
| `/master/regions` | `parent_id`, `kind` |
| `/master/minimum-wages` | `region_id`, `sector`, `as_of_date`, `type`, `verification_status` |
| `/master/salary-benchmarks` | Deprecated; no longer used by recommendation generation |
| `/master/industries` | — (`code`, `name`) |
| `/master/job-positions`, `/master/job-levels` | — (`code`, `name`) |
| `/master/wage-rules` | `region_id`, `as_of_date` |

Validation highlights: synthetic references cannot be `VERIFIED`; verified rows cannot reference a
synthetic region (`422 SYNTHETIC_REFERENCE`); approved wage rules require verified non-synthetic
evidence and an approval reference; benchmark `sample_size ≥ 1`; wage-rule weekly-hours and tenure
intervals must be ordered.

### Employees and history

| Method & path | Capability | Notes |
|---|---|---|
| `GET /employees` | read | Required `company_id`; optional `department`, `job_position_id`, `job_level_id` |
| `POST /employees` | write | Tenant unique `employee_code`; location and grade must belong to the company; grade must match position and level |
| `GET /employees/{id}` | read | Tenant-scoped |
| `PATCH /employees/{id}` | write | Merged validation, optimistic `version`; references re-validated |
| `GET/POST /employees/{id}/assessments` | read / write | Five scores 0–100, period, rubric version, evidence; period cannot precede `join_date`; evaluator is the caller |
| `GET/POST /employees/{id}/salaries` | read / write | Non-negative basic salary and allowances; effective date cannot precede `join_date`; one row per employee/effective date |

### Recommendations, simulation and finalization

| Method & path | Capability | Notes |
|---|---|---|
| `POST /recommendations/input-version` | analyze | Body: `{company_id, employee_id, assessment_id, as_of_date, financial_period_id}` → `{input_version}` (64-hex SHA-256) |
| `POST /recommendations/generate` | analyze + idempotency | Same body plus `input_version`; returns 201 `RecommendationOut` |
| `POST /recommendations/simulate` | simulate | `{recommendation_id, proposed_basic_salary, effective_date}` → `SimulationOut` |
| `POST /recommendations/simulate-batch` | simulate | `{scenarios: [SimulateRequest, ...]}` 1–100 unique recommendation IDs → `BatchSimulationOut` |
| `GET /recommendations` | read | Required `company_id`; optional `employee_id`, `status` |
| `GET /recommendations/{id}` | read | Stored snapshot output; never recomputed from current master data |
| `POST /recommendations/{id}/save` | save + idempotency | Body `{version}` → finalized `RecommendationOut` with `saved_at` |

Generate constraints: the assessment must belong to the employee and end on/before `as_of_date`; the
financial period must cover `as_of_date`; all IDs must belong to the company. Generation loads all
inputs from the database and compares their fingerprint to `input_version`; mismatch → 409.

`RecommendationOut` fields: `id`, `company_id`, `employee_id`, `created_at`, `saved_at`, `version`,
`score`, `breakdown`, `market_range` (always `null` for new recommendations), `fair_range`, `affordable_salary`, `recommended_salary`,
`current_salary`, `gap`, `financial_impact`, `reasons`, `warnings`, `source_refs`, `rule_version`,
`weight_version`, `engine_version`, `input_version`, `status`
(`READY` | `REVIEW_REQUIRED` | `INSUFFICIENT_DATA`).

New recommendations use salary grade plus compensation policy internal minimum for `fair_range`;
salary benchmarks are not loaded or required. Existing recommendation snapshots may still contain
their historical `market_range`.

`FinancialImpact`/`SimulationOut` fields: `monthly_salary_delta`, `annualized_salary_delta`,
`projected_annual_payroll`, `projected_payroll_ratio`, `projected_remaining_budget`,
`annual_raise_budget_remaining`, `effective_months`, `effective_period_delta`, `effective_date`,
`warnings`, `basis = BASIC_SALARY_ONLY`; simulation adds `recommendation_id`, `input_version`,
`data_basis = RECOMMENDATION_SNAPSHOT`. Batch adds `company_id`, per-scenario `results`, and
`cumulative_impact`. Simulation never writes salary records or reserves budget; batch requires one
company, identical financial snapshot/policy set and distinct employees.

### Example flow

```bash
# 0. Log in to obtain a local bearer token (do not embed real passwords in shell history)
TOKEN=$(curl -s -X POST http://localhost:8081/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"<password>"}' | jq -r .access_token)

# 1. Fetch the authoritative input fingerprint
curl -s -X POST http://localhost:8081/api/v1/recommendations/input-version \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"company_id":"...","employee_id":"...","assessment_id":"...","financial_period_id":"...","as_of_date":"2026-12-01"}'

# 2. Generate and persist an immutable draft (idempotent)
curl -s -X POST http://localhost:8081/api/v1/recommendations/generate \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -H "Idempotency-Key: generate-2026-12-01" \
  -d '{"company_id":"...","employee_id":"...","assessment_id":"...","financial_period_id":"...","as_of_date":"2026-12-01","input_version":"<sha256>"}'

# 3. Simulate a scenario against the snapshot (no writes to salary)
curl -s -X POST http://localhost:8081/api/v1/recommendations/simulate \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"recommendation_id":"...","proposed_basic_salary":"8500000","effective_date":"2026-12-01"}'

# 4. Record the human decision (finalize snapshot, optimistic version, idempotent)
curl -s -X POST http://localhost:8081/api/v1/recommendations/<id>/save \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -H "Idempotency-Key: save-2026-12-01" -d '{"version":1}'
```

The first platform administrator must be provisioned out-of-band with
`scripts/manage_account.py --username <name> --platform-admin` using the database owner connection.
Subsequent regular users, memberships and companies are managed through the identity/company endpoints
above; password resets use `scripts/manage_account.py --username <name> --reset-password`.

> **PRD deviation:** BE-01 originally specified OIDC token validation. By product decision this
> implementation uses local username/password login with HS256 bearer tokens; see
> [`OPEN_DECISIONS.md`](OPEN_DECISIONS.md) OD-14.
