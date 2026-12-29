# Architecture

## Style

Modular monolith: `API (FastAPI) → service → pure domain engine → repository → PostgreSQL`.

- **API** (`app/api/v1`, `app/api/dependencies.py`): HTTP contracts, authentication dependency, pagination,
  request/response schemas. No business decisions.
- **Services** (`app/services`): one database transaction per request, authorization-aware orchestration,
  idempotency, snapshots, audit.
- **Engine** (`app/engine`): pure functions over Pydantic/Decimal inputs. No database, clock or network
  access. Inputs are validated DB snapshots, so identical inputs always produce identical output.
- **Repository** (`app/repositories/store.py`): tenant-scoped queries, optimistic updates, idempotency
  insert/select, transactional audit rows.
- **Database** (`app/models`, `migrations`): PostgreSQL 17, SQLAlchemy 2.x sync + psycopg 3, Alembic.
  UUID primary keys, `NUMERIC(20,2)` money, UTC timestamps, composite tenant foreign keys and triggers.

Transactions run at `REPEATABLE READ` (`app/db/session.py`). Serialization/deadlock failures
(`40001`, `40P01`) are returned as `409 TRANSACTION_RETRY` so callers retry with the same idempotency
key. Integrity violations return `409 DATA_CONFLICT`. Errors share the body
`{code, message, field_errors, request_id}`.

## Data model

21 tables created by `migrations/versions/0001_initial.py`; hardening constraints/indexes in
`0002_hardening.py`; `0003_local_auth.py` adds nullable `users.password_hash`.

### Local authentication

PRD BE-01 OIDC was replaced by product decision with local username/password login. `POST
/api/v1/auth/login` verifies an active account where `issuer = "local"` and `subject = username`
against its scrypt hash and issues an HS256 JWT (`iss=local`, `aud=ecis-api`, `token_use=access`,
signed with `AUTH_JWT_SECRET`, TTL `AUTH_TOKEN_TTL_MINUTES`). All other `/api/v1` routes verify the
bearer token and resolve the user by `(iss, subject)`; claims never grant tenant access. Platform
administrators are created and passwords reset only through the owner-run
`scripts/manage_account.py`; platform administrators can create regular local accounts through
`POST /api/v1/users`. Development seed accounts exist only in `ENVIRONMENT=development`.

| Area | Tables |
|---|---|
| Identity | `users`, `memberships`, `audit_logs`, `idempotency_records` |
| Company | `companies`, `company_locations`, `company_financials`, `compensation_policies`, `salary_grades` |
| Master | `regions`, `industries`, `job_positions`, `job_levels`, `regional_minimum_wages`, `salary_benchmarks`, `wage_rules` |
| Employee | `employees`, `employee_assessments`, `employee_salaries`, `scoring_weights` |
| Analysis | `salary_recommendations` |

Key invariants:

- All tenant entities carry `company_id` with an index. Composite FKs prevent linking an employee to
  another tenant's location/grade or an assessment/salary/recommendation to another tenant's employee.
- Unique constraints: `(company_id, employee_code)`, `(company_id, period_start, period_end)` for
  financials, `(employee_id, period_start, period_end, rubric_version)` for assessments,
  `(employee_id, effective_date)` for salaries, `(company_id, rule_version)` for policies/weights,
  `(company_id, code, effective_start)` for grades, `(company_id, actor_id, operation, key)` for
  idempotency, `(issuer, subject)` for users, `(company_id, user_id)` for memberships.
- Check constraints exist both in Pydantic and PostgreSQL: score ranges, non-negative money, weight
  totals = 100, percentile ordering, band ordering, effective date ordering, role/status enums,
  synthetic references cannot be `VERIFIED`, approval enum values, positive benchmark `sample_size`.
- Domain protection is also enforced in SQL: append-only tables have `BEFORE UPDATE OR DELETE`
  triggers; recommendation updates are limited to finalization (`saved_at` set and `version = old+1`)
  while unsaved, and are impossible once saved or on delete.
- Append-only/history tables: `company_locations`, `company_financials`, `compensation_policies`,
  `salary_grades`, `employee_assessments`, `employee_salaries`, `scoring_weights`,
  `regional_minimum_wages`, `salary_benchmarks`, `wage_rules`, `audit_logs`, `regions`, `industries`,
  `job_positions`, `job_levels`.
- Mutable tables: `companies`, `employees`, `memberships` (optimistic `version`), `users.active`
  (runtime role can update only `active`; `password_hash` is set on insert and reset only by the
  owner-run CLI), `salary_recommendations` (finalization only), `idempotency_records.response`.

### Effective dating

Reference/policy records use `effective_start`/`effective_end` (inclusive). The repository filters
`effective_start <= as_of` and `(effective_end IS NULL OR effective_end >= as_of)`. There is no database
exclusion constraint against overlapping versions: if more than one active policy, weight set,
benchmark pair or applicable wage matches, the engine reports an ambiguity conflict instead of
selecting arbitrarily. `GET /companies/{id}/metrics` returns `409 AMBIGUOUS_PERIOD` when multiple
financial periods cover the date unless `financial_period_id` is supplied.

### History correction limitation

History/reference rows are append-only by design: the API exposes creation/list only and PostgreSQL
triggers reject `UPDATE`/`DELETE`. Consequently there is no API workflow to edit or void an already
recorded assessment, salary, financial period, policy or audit row; corrections require a new row with
a distinct effective key (e.g. new effective date) or an explicitly approved database-owner procedure.
A correction/void workflow is an open decision (`OPEN_DECISIONS.md`).

## Recommendation engine

`app/engine/recommendation.py` (`ENGINE_VERSION = "ecis-rules-0.1.0"`) consumes an `EngineInput`
snapshot loaded from the database and returns a `RecommendationResult`. Decimal arithmetic runs with
40-digit precision; money is quantized to 2 decimals with `ROUND_HALF_UP` only at output boundaries.

1. **Score** (`employee_scoring.py`): weighted sum `Σ(score × weight / 100)` over performance,
   competency, responsibility, experience and contribution. Weights must total exactly 100. Missing
   scores or weights are rejected at validation/`INSUFFICIENT_DATA`. PRD fixture 92/85/85/80/90 with
   30/25/20/15/10 weights yields `86.85`. Identity, education and certifications never affect pay.
2. **Policy, grade, weights**: exactly one active policy, active approved salary grade matching the
   employee's position and level, and exactly one active approved weight set matching position and
   rubric version. Missing items produce `INSUFFICIENT_DATA`; unapproved/ambiguous/mismatched items
   produce `REVIEW_REQUIRED`.
3. **Market range** (`salary_benchmark.py`): considers only `VERIFIED`, non-synthetic, `IDR`,
   `MONTHLY_BASIC` benchmarks matching company industry, employee position/level and work location
   (`city_id` or `province_id`), active on `as_of_date`, containing both policy percentiles
   (`lower_percentile`, `upper_percentile`). Rows are grouped by source/version/period/effective range;
   exactly one complete non-inverted P25/P75 pair is required. No fallback is applied — missing data is
   `INSUFFICIENT_DATA`, ambiguity is `REVIEW_REQUIRED`.
4. **Fair range** (`salary_grade.py`): intersection of market range with the grade band, where the
   grade lower bound is raised by an optional `policy.internal_minimum`. An empty intersection is
   `REVIEW_REQUIRED`.
5. **Wage regulation** (`wage_validation.py` + `wage_rules`/`regional_minimum_wages`): the policy's
   wage rule must be `APPROVED`, `VERIFIED`, non-synthetic and have an approval reference; region,
   sector, employment status, weekly hours, tenure and effective dates must match the employee/location.
   Exactly one verified, non-synthetic wage reference of the rule's type/region/sector must be active.
   Floor = wage amount (or wage − fixed allowance for `BASIC_FIXED`). The floor can only raise the fair
   range minimum; if it exceeds the fair maximum the result is `REVIEW_REQUIRED`, never a silent
   override. Current basic salary below the floor is flagged. Missing/unverified inputs produce
   `REVIEW_REQUIRED` without a compliance claim.
6. **Financial capacity** (`financial_analysis.py`):
   - annualized payroll = `monthly_payroll × 12` (run-rate assumption);
   - net margin = `annual_net_profit / annual_revenue × 100`;
   - payroll ratio = annualized payroll / annual revenue × 100;
   - revenue/profit per employee = annual value / `company.employee_count`;
   - remaining budget = `annual_payroll_budget − annualized payroll`;
   - zero denominators return `null`; negative net profit and negative cash flow are valid inputs but
     add `NEGATIVE_NET_PROFIT` / `NEGATIVE_CASH_FLOW` review conflicts;
   - payroll must explicitly state `payroll_includes_active_employees = true` before deltas/affordability
     are computed, otherwise `PAYROLL_INCLUSION_UNCONFIRMED`;
   - affordable salary = current basic salary + `min(payroll budget headroom, annual raise budget −
     committed annual raises) / 12`, floored at 0 (never negative);
   - raise budget and payroll budget are capped by the tighter limit without double counting.
7. **Placement and recommendation**: only when no missing data or blocking conflicts remain, policy
   placement is `APPROVED`, capacity and equity policies are approved, and the fair range exists, the
   linear formula `min + score/100 × (max − min)` is evaluated inside the validated fair band. A
   candidate below current salary is not proposed (`AUTOMATIC_SALARY_REDUCTION_BLOCKED`). When missing
   data or a blocking conflict exists, `recommended_salary` is `null` and the fair range is still
   returned. Affordability conflicts such as `EXISTING_BUDGET_DEFICIT` or
   `FAIR_BAND_EXCEEDS_CAPACITY` keep the status `REVIEW_REQUIRED` without suppressing the validated
   fair-band candidate. The engine estimates basic salary only; THR, tax, benefits and allowances are
   excluded and labeled as estimates.
8. **Simulation** (`simulation.py`): delta monthly = proposed − current; annualized delta = ×12;
   projected payroll = annual run-rate + annual delta; remaining budget and raise-budget remainder
   recomputed; budget conflicts become warnings. Optional effective-period impact is computed only
   when policy `proration = FULL_MONTHS`, the effective date is day 1 and the financial period ends on
   the last day of a month; otherwise `effective_months`/`effective_period_delta` stay `null` with
   `EFFECTIVE_PERIOD_REQUIRES_APPROVED_PRORATION`. A user-requested reduction is labeled as a scenario
   warning; simulation never writes salary history and never reserves budget.

### Status semantics

| Status | When |
|---|---|
| `READY` | No missing required data and no conflicts; approved rules/references validated |
| `REVIEW_REQUIRED` | Conflicts or unapproved/ambiguous/unverified rules, bands, budgets, regulation or benchmarks |
| `INSUFFICIENT_DATA` | Required input or reference is missing (policy, grade, weights, benchmark, salary, wage data) |

`affordable_salary` shortfall relative to the fair band, existing budget deficits, and exceeding
regular-raise limits are recorded as warnings/conflicts that keep the fair range visible; budget can
never lower the fair range or justify a reduction.

## Generate, finalize, snapshot and idempotency

- `POST /api/v1/recommendations/input-version` loads the authoritative DB inputs for
  `(company, employee, assessment, as_of_date, financial_period_id)` and returns the SHA-256
  fingerprint of `{engine_version, inputs}`. `POST .../generate` requires this `input_version`.
- If inputs changed after the version was fetched, generation fails with
  `409 INPUT_VERSION_CONFLICT`. Client-supplied scores/budgets are never accepted — the request only
  carries identifiers, date and fingerprint.
- `salary_recommendations.input_snapshot` stores the full engine input JSON; `output` stores the result;
  `input_version`, `engine_version`, `created_by` and timestamps are stored alongside.
- `Idempotency-Key` is required for generate and save. Records are keyed by
  `(company_id, actor_id, operation, key)` with a request hash. Same key + same request returns the
  stored response; same key + different request returns `409 IDEMPOTENCY_CONFLICT`. Concurrent
  duplicate requests use `INSERT ... ON CONFLICT DO NOTHING` so exactly one snapshot is created.
- Save finalizes with optimistic `version` (`VersionRequest.version`), sets `saved_at`, increments
  `version`, writes an audit row and stores the idempotent response in the same transaction. Stale
  version → `409 VERSION_CONFLICT`; already finalized with a new key → `409 ALREADY_FINALIZED`.
  The database trigger forbids changing input/output/metadata or the saved snapshot afterwards.
- Master data updates never modify stored snapshots; `GET /recommendations/{id}` returns the stored
  output plus current `saved_at`/`version`.

## Simulation and batch

`POST /recommendations/simulate` loads the saved recommendation snapshot (never current master data),
requires a salary and confirmed payroll inclusion, validates `effective_date` lies inside the financial
period, returns `SimulationOut`/`FinancialImpact` with `data_basis = RECOMMENDATION_SNAPSHOT`, adds
`SNAPSHOT_SCENARIO_NOT_CURRENT_BUDGET_RESERVATION`, and writes a `recommendation.simulate` audit row.
No salary or budget row is written.

`POST /recommendations/simulate-batch` accepts 1–100 unique recommendation IDs. All snapshots must
belong to the same company, have identical financial snapshot and policy set, and cover distinct
employees; otherwise `422 INCOMPATIBLE_SCENARIOS` or `422 DUPLICATE_EMPLOYEE`. Cumulative impact sums
monthly deltas and recomputes projected payroll/budgets on the shared financial snapshot; effective
period deltas are summed only when every scenario has an approved proration result, otherwise a
warning is added. Cumulative result deliberately does not reserve budget.

## Audit

`Repository.audit` records `actor_id`, optional `company_id`, `action`, `entity`, `entity_id`,
`request_id`, and `change_metadata = {fields: [names], version, reason}` in the same transaction as the
mutation. Only field names — never values or salary amounts — are stored. Company/membership scoped
audit retrieval (`GET /companies/{id}/audit-logs`) is ADMIN-only. Global master/user audit rows have
`company_id = null` and are retained in the database but intentionally not exposed through the company
endpoint; platform-level audit viewing is outside the PRD API contract.
