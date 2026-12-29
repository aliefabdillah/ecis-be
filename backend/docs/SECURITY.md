# Security model and residual risks

This document describes what is implemented in the MVP and what still requires production
infrastructure or human review. Implemented controls are covered by automated tests where noted in
[`TEST_REPORT.md`](TEST_REPORT.md); production controls marked **not verified** have not been exercised.

## Authentication and identity

- **Local login (PRD BE-01 deviation):** `POST /api/v1/auth/login` accepts `{username, password}` and
  issues a signed bearer token. Every other `/api/v1` route depends on bearer-token verification
  (`app/api/dependencies.py`, `app/core/security.py`); `GET /health` and `/auth/login` are the only
  unauthenticated routes. There is no development bypass or unsigned-token mode. The OIDC/Keycloak
  integration was removed by product decision; see `OPEN_DECISIONS.md` OD-14.
- Passwords are stored only as salted scrypt hashes (`hashlib.scrypt`, N=2^14, r=8, p=1, 16-byte
  random salt, 32-byte digest) in `users.password_hash`; plaintext passwords are never persisted,
  logged or returned. Verification is constant-time via `hmac.compare_digest`. Account creation
  requires 12–1024 characters; login accepts up to 1024 characters.
- Login looks up only active accounts with `issuer = "local"` and `subject = username`. Invalid
  password, unknown username, inactive user and local users without a password hash all execute a
  scrypt verification against a stored/dummy hash and return the same generic
  `401 INVALID_CREDENTIALS`, avoiding account-existence or inactive-state disclosure.
- Bearer tokens are HS256 JWTs signed with `AUTH_JWT_SECRET` (at least 32 bytes). Verification
  accepts only HS256, requires `iss=local`, `aud=ecis-api`, `sub`, `iat`, `exp` (zero leeway) and
  `token_use=access`, and rejects tokens over 16 KiB. Lifetime defaults to 480 minutes
  (`AUTH_TOKEN_TTL_MINUTES`, 1–10080). Token claims never grant tenant access.
- Identity is resolved by `(iss, sub)` against active `users`. Unknown or inactive users receive
  `403 IDENTITY_NOT_PROVISIONED`; tokens for deactivated users therefore stop working on the next
  request. Tokens are otherwise stateless: a password reset or `AUTH_JWT_SECRET` rotation does not
  invalidate already-issued tokens until expiry (secret rotation invalidates all tokens at once).
- Production settings reject short/placeholder `AUTH_JWT_SECRET`, wildcard CORS/trusted hosts,
  non-HTTPS or localhost browser origins, and placeholder database credentials (`app/core/config.py`),
  and disable `/docs` and `/openapi.json`.
- The first platform administrator is created out-of-band by `scripts/manage_account.py --username
  <name> --platform-admin` using the database owner connection and an interactive password prompt.
  There are no default production passwords. Platform administrators can create regular local
  accounts through `POST /users`; password resets are owner-only via
  `scripts/manage_account.py --username <name> --reset-password`. The runtime role cannot update
  `users.password_hash` (tested in `test_security.py`). Development seed accounts and their documented
  password are development-only.
- **Not verified:** production login-specific throttling/lockout, MFA/SSO (not included in local
  auth), secret rotation/key management, session logout/revocation semantics, and Docker/Compose
  end-to-end login through nginx. The reference nginx limit is a general per-IP request limit, not a
  dedicated credential-stuffing control.

## Authorization and tenant isolation

- Access is granted per company through an active `memberships` row with role `ADMIN`, `HR`, or
  `STAKEHOLDER`. Capabilities are deny-by-default (`app/core/permissions.py`):
  `read`/`simulate`/`save` for all roles; `write`/`analyze` for ADMIN and HR; `manage` for ADMIN.
- Platform administration is a separate `users.is_platform_admin` flag. Company creation, user
  provisioning/deactivation, and global master-data writes require it and are not tenant roles.
  `is_platform_admin` cannot be set through the API.
- Every company-scoped lookup calls the repository membership check. An authenticated user who is
  not an active member receives `404` rather than learning that the company exists. Foreign-company
  IDs in bodies (employees, locations, grades, assessments, financial periods, master references)
  are rejected with `404`/`422`; composite tenant foreign keys and checks provide a second database
  layer, tested directly with SQL.
- Self-protection rules prevent the last administrator from demoting or deactivating their own
  membership and prevent self-deactivation (`409 SELF_DEMOTION` / `SELF_DEACTIVATION`). Inactive
  memberships are denied immediately on the next request.
- Master-data reads are available to any authenticated user; writes are platform-admin only.
  Company audit logs and membership management are ADMIN-only. Stakeholders can read, simulate and
  finalize recommendations but cannot create/modify inputs or generate analyses.
- **Not verified:** four-eyes approval, separation-of-duties for platform administrators, and
  enterprise role-mapping approval. The role matrix is the PRD default pending stakeholder sign-off
  (`OPEN_DECISIONS.md`).

## Data protection, integrity and privacy

- Money uses `Decimal`/`NUMERIC(20,2)` and is serialized as strings. Request schemas reject floats,
  booleans, NaN/Infinity, and values exceeding column precision. Calculations use a 40-digit decimal
  context; calculated outputs use a wider text serializer only at response boundaries.
- API errors return only `{code, message, field_errors, request_id}`. Unexpected exceptions return a
  generic `500 INTERNAL_ERROR`; database errors do not echo SQL or parameters. Request logs contain
  request ID, method, route template, status, duration, and stack file/line/function names only on
  failure — never headers, salaries, request bodies, or exception messages.
- Audit rows are written in the same transaction as the mutation with actor, company, action, entity,
  request ID, entity version and optional reason, plus **field names only**. No values or salary
  amounts are stored in `audit_logs`.
- History/reference rows are append-only by PostgreSQL triggers; saved recommendation snapshots
  cannot be updated or deleted, and unsaved drafts can only be finalized once. This preserves the
  evidence behind decisions even if current master data changes later.
- `Idempotency-Key` records are scoped by `(company_id, actor_id, operation, key)` and include a
  request hash. Reuse with a different request returns `409 IDEMPOTENCY_CONFLICT`.
- CORS uses an explicit origin allowlist (wildcards rejected), and `TrustedHostMiddleware` uses an
  explicit host allowlist. `X-Request-ID` is validated against a safe character/length pattern before
  being accepted and is always returned.
- The reference edge config (`deploy/edge/nginx.conf`) hides server tokens, limits request bodies to
  1 MB, adds basic security headers, and applies a per-IP request-rate limit returning the same JSON
  error shape. **Not verified:** nginx syntax/runtime, distributed rate limiting behind multiple edge
  replicas, client-IP trust if deployed behind another proxy/load balancer, and WAF/DDoS protection.
  HTTP direct to uvicorn does not have the edge limit.

## Database least privilege

- Migrations and owner-only provisioning connect with the schema owner (`DATABASE_URL`). The API
  should connect with a separate login role created by `scripts/provision_runtime.py` (or
  `deploy/postgres/01-runtime-role.sh` plus the provisioning script).
- `provision_runtime.py` revokes `PUBLIC` database privileges and `CREATE` on `public`, grants only
  `CONNECT`/`USAGE`, and grants:
  - `SELECT, INSERT` plus column-level `UPDATE` only on mutable API columns for `users`, `companies`,
    `memberships`, `employees`, `salary_recommendations` and `idempotency_records`;
  - `SELECT, INSERT` only for append-only tables;
  - `SELECT` only on `alembic_version`.
- No `DELETE`, `TRUNCATE`, DDL, trigger, sequence, or schema-owner rights are granted. Privileges are
  verified by integration tests against a disposable PostgreSQL role, including API login and flow
  through generate/save/simulate/company update/financial create/user provisioning while connecting as
  that restricted role. Tests also confirm denial of `DELETE`, `TRUNCATE`, `CREATE/ALTER/DROP`, and
  UPDATE of protected columns such as `users.is_platform_admin`, `users.password_hash`, financial
  amounts, or recommendation output.
- **Operational note:** grants are applied to the tables/columns present when the script runs. Run it
  after every migration; a future migration that adds tables or mutable columns must update
  `provision_runtime.py` before the API can use them.
- Compose creates the runtime login at first database initialization and runs the provisioning
  script in the one-shot `migrate` service. The Compose initialization script has not been executed
  here because Docker was unavailable; the equivalent `provision_runtime.py` path is test-verified.

## Transport, secrets and at-rest controls

- Production requires HTTPS for browser origins; the repository Compose stack terminates HTTP on the
  local edge and is intended for local development only. **Not included:** TLS certificates, HTTPS
  redirect/HSTS at the edge, automated certificate renewal, mTLS to the database, KMS-backed encryption
  at rest, secrets-manager integration, or JWT-signing-key rotation procedures. These are production
  blockers listed in `OPEN_DECISIONS.md`.
- Secrets (database password, runtime password, `AUTH_JWT_SECRET`) are supplied through environment
  variables/`.env` (never committed; `.env` is ignored) and are not baked into the image. For production
  use a secret manager or orchestrator secret store, not a plaintext Compose `.env`. Backups include
  password hashes and must be protected like the primary database.
- Backups contain personal and financial data and must be encrypted, access-controlled and tested.
  No backup/restore drill has been run here; see `DEPLOYMENT.md`.
- No automated retention, deletion, anonymization, or data-subject request workflow exists. History
  is intentionally preserved; retention periods and UU PDP obligations require legal/HR policy.

## Known limitations and required approvals

1. Docker Compose, nginx runtime, and the container image build were not executable on the development
   workstation (Docker absent). Syntax was checked for YAML; image tags/digests were resolved from
   registries. Behavioral validation remains required, including local login through the edge.
2. Local-auth production hardening (login-specific brute-force throttling/lockout, MFA/SSO decision,
   JWT secret rotation and revocation policy), HTTPS/TLS, secrets management, encryption at rest,
   monitoring, and backup/restore must be implemented and reviewed by infrastructure/security owners.
3. Load/performance targets (p95 CRUD <500 ms, generate <2 s at 20 concurrent users with 1,000
   employees) and abuse rate limits have not been load-tested.
4. The audit view is company-scoped and ADMIN-only. Platform-level audit reads (global master/users)
   are stored but not exposed by an API, and no external audit pipeline exists.
5. Salary history and assessments can be corrected only by adding a new row with a new effective key
   or by an approved owner procedure; no edit/void API exists. This is a deliberate immutability
   trade-off requiring a documented policy.
6. JWT validation is stateless; user-active and membership role/active checks are read from the
   database on each request, so deactivation/role changes apply immediately. A password reset does not
   revoke already-issued tokens: they remain usable until expiry unless the user is deactivated or
   `AUTH_JWT_SECRET` is rotated (which invalidates all tokens). Keep `AUTH_TOKEN_TTL_MINUTES` short and
   protect the signing secret.
7. The repository does not include a security review attestation or penetration test.
