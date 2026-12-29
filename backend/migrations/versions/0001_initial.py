"""Initial ECIS schema, frozen independently of application models."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

MONEY = sa.Numeric(20, 2)
SCORE = sa.Numeric(7, 4)
PERCENT = sa.Numeric(9, 4)


def col(name, type_, nullable=False, foreign=None, primary=False):
    args = [sa.ForeignKey(foreign)] if foreign else []
    return sa.Column(name, type_, *args, nullable=nullable, primary_key=primary)


def company():
    return col("company_id", sa.Uuid(), foreign="companies.id")


def effective():
    return [
        col("effective_start", sa.Date()),
        col("effective_end", sa.Date(), nullable=True),
        sa.CheckConstraint(
            "effective_end IS NULL OR effective_start <= effective_end", name="period"
        ),
    ]


def table(name, *columns, tenant=False, indexes=()):
    op.create_table(
        name,
        col("id", sa.Uuid(), primary=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        *([company()] if tenant else []),
        *columns,
    )
    if tenant:
        op.create_index(f"ix_{name}_company_id", name, ["company_id"])
    for field in indexes:
        op.create_index(f"ix_{name}_{field}", name, [field])


def criteria():
    return [
        col(name, SCORE)
        for name in ("performance", "competency", "responsibility", "experience", "contribution")
    ]


def upgrade():
    table(
        "users",
        col("issuer", sa.String(500)),
        col("subject", sa.String(255)),
        col("active", sa.Boolean()),
        col("is_platform_admin", sa.Boolean()),
        sa.UniqueConstraint("issuer", "subject"),
    )
    table(
        "companies",
        col("name", sa.String(200)),
        col("industry", sa.String(100)),
        col("subindustry", sa.String(100), True),
        col("employee_count", sa.Integer()),
        col("established_year", sa.Integer(), True),
        col("company_size", sa.String(50)),
        col("branch_count", sa.Integer()),
        col("business_model", sa.String(200), True),
        col("version", sa.Integer()),
        col("synthetic", sa.Boolean()),
        sa.CheckConstraint("employee_count >= 0 AND branch_count >= 0", name="counts"),
        sa.CheckConstraint("version > 0", name="version"),
    )
    table(
        "memberships",
        col("user_id", sa.Uuid(), foreign="users.id"),
        col("role", sa.String(20)),
        col("active", sa.Boolean()),
        col("version", sa.Integer()),
        sa.UniqueConstraint("company_id", "user_id"),
        sa.CheckConstraint("role IN ('ADMIN','HR','STAKEHOLDER')", name="role"),
        tenant=True,
    )
    table(
        "regions",
        col("code", sa.String(30)),
        col("name", sa.String(200)),
        col("kind", sa.String(20)),
        col("parent_id", sa.Uuid(), True, "regions.id"),
        col("synthetic", sa.Boolean()),
        sa.UniqueConstraint("code"),
        sa.CheckConstraint("kind IN ('PROVINCE','CITY','REGENCY')", name="kind"),
        sa.CheckConstraint(
            "(kind = 'PROVINCE' AND parent_id IS NULL) OR (kind <> 'PROVINCE' AND parent_id IS NOT NULL)",
            name="parent",
        ),
        indexes=["parent_id"],
    )
    for name in ("industries", "job_positions", "job_levels"):
        table(
            name,
            col("code", sa.String(100)),
            col("name", sa.String(200)),
            sa.UniqueConstraint("code"),
        )
    table(
        "company_locations",
        col("province_id", sa.Uuid(), foreign="regions.id"),
        col("city_id", sa.Uuid(), True, "regions.id"),
        col("name", sa.String(200)),
        col("work_mode", sa.String(40)),
        sa.UniqueConstraint("company_id", "id"),
        tenant=True,
    )
    table(
        "company_financials",
        col("period_start", sa.Date()),
        col("period_end", sa.Date()),
        col("annual_revenue", MONEY),
        col("annual_net_profit", MONEY),
        col("monthly_payroll", MONEY),
        col("annual_payroll_budget", MONEY),
        col("cash_flow", MONEY, True),
        col("operating_cost", MONEY),
        col("growth", PERCENT, True),
        col("projected_revenue", MONEY, True),
        col("committed_annual_raises", MONEY),
        col("payroll_includes_active_employees", sa.Boolean()),
        col("basis", sa.String(40)),
        sa.UniqueConstraint("company_id", "id"),
        sa.UniqueConstraint("company_id", "period_start", "period_end"),
        sa.CheckConstraint("period_start <= period_end", name="period"),
        sa.CheckConstraint(
            "annual_revenue >= 0 AND monthly_payroll >= 0 AND annual_payroll_budget >= 0 "
            "AND operating_cost >= 0 AND committed_annual_raises >= 0",
            name="nonnegative",
        ),
        tenant=True,
    )
    table(
        "wage_rules",
        col("region_id", sa.Uuid(), foreign="regions.id"),
        col("sector", sa.String(100), True),
        col("employment_status", sa.String(40)),
        col("min_weekly_hours", sa.Numeric(6, 2)),
        col("max_weekly_hours", sa.Numeric(6, 2)),
        col("min_tenure_months", sa.Integer()),
        col("max_tenure_months", sa.Integer(), True),
        col("wage_type", sa.String(10)),
        col("components", sa.String(20)),
        col("approval_status", sa.String(20)),
        col("approval_reference", sa.Text(), True),
        col("source_url", sa.Text()),
        col("verification_status", sa.String(20)),
        col("synthetic", sa.Boolean()),
        col("rule_version", sa.String(100)),
        *effective(),
        sa.CheckConstraint("wage_type IN ('UMP','UMK','UMSK')", name="type"),
        sa.CheckConstraint("components IN ('BASIC','BASIC_FIXED')", name="components"),
        sa.CheckConstraint("approval_status IN ('DRAFT','APPROVED')", name="approval"),
        indexes=["region_id"],
    )
    table(
        "compensation_policies",
        col("internal_minimum", MONEY, True),
        col("target_percentile", SCORE, True),
        col("lower_percentile", SCORE),
        col("upper_percentile", SCORE),
        col("review_cycle", sa.String(100)),
        col("max_regular_raise_pct", PERCENT, True),
        col("annual_raise_budget", MONEY, True),
        col("rule_version", sa.String(100)),
        col("placement_status", sa.String(20)),
        col("placement_formula", sa.String(30)),
        col("approval_reference", sa.Text(), True),
        col("capacity_approved", sa.Boolean()),
        col("equity_approved", sa.Boolean()),
        col("proration", sa.String(30)),
        col("wage_rule_id", sa.Uuid(), True, "wage_rules.id"),
        *effective(),
        sa.UniqueConstraint("company_id", "rule_version"),
        sa.CheckConstraint("placement_status IN ('DRAFT','APPROVED')", name="approval"),
        sa.CheckConstraint("lower_percentile < upper_percentile", name="percentiles"),
        tenant=True,
    )
    table(
        "salary_grades",
        col("code", sa.String(100)),
        col("job_position_id", sa.Uuid(), foreign="job_positions.id"),
        col("job_level_id", sa.Uuid(), foreign="job_levels.id"),
        col("minimum", MONEY),
        col("midpoint", MONEY),
        col("maximum", MONEY),
        col("basis", sa.String(40)),
        col("currency", sa.String(3)),
        col("approved", sa.Boolean()),
        col("approval_reference", sa.Text(), True),
        *effective(),
        sa.UniqueConstraint("company_id", "id"),
        sa.UniqueConstraint("company_id", "code", "effective_start"),
        sa.CheckConstraint(
            "minimum >= 0 AND minimum <= midpoint AND midpoint <= maximum", name="band"
        ),
        tenant=True,
    )
    table(
        "employees",
        col("employee_code", sa.String(100)),
        col("name", sa.String(200)),
        col("department", sa.String(200)),
        col("job_position_id", sa.Uuid(), foreign="job_positions.id"),
        col("job_level_id", sa.Uuid(), foreign="job_levels.id"),
        col("salary_grade_id", sa.Uuid(), True),
        col("location_id", sa.Uuid()),
        col("employment_status", sa.String(40)),
        col("join_date", sa.Date()),
        col("weekly_hours", sa.Numeric(6, 2)),
        col("experience", sa.Numeric(6, 2)),
        col("education", sa.String(200), True),
        col("certifications", JSONB()),
        col("version", sa.Integer()),
        sa.UniqueConstraint("company_id", "id"),
        sa.UniqueConstraint("company_id", "employee_code"),
        sa.ForeignKeyConstraint(
            ["company_id", "location_id"], ["company_locations.company_id", "company_locations.id"]
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "salary_grade_id"], ["salary_grades.company_id", "salary_grades.id"]
        ),
        sa.CheckConstraint("weekly_hours >= 0 AND experience >= 0 AND version > 0", name="values"),
        tenant=True,
    )
    table(
        "scoring_weights",
        col("job_position_id", sa.Uuid(), foreign="job_positions.id"),
        col("weight_version", sa.String(100)),
        col("rubric_version", sa.String(100)),
        *criteria(),
        col("approval_status", sa.String(20)),
        col("approval_reference", sa.Text(), True),
        *effective(),
        sa.UniqueConstraint("company_id", "weight_version"),
        sa.CheckConstraint(
            "performance + competency + responsibility + experience + contribution = 100",
            name="total",
        ),
        sa.CheckConstraint(
            "performance BETWEEN 0 AND 100 AND competency BETWEEN 0 AND 100 AND "
            "responsibility BETWEEN 0 AND 100 AND experience BETWEEN 0 AND 100 AND contribution BETWEEN 0 AND 100",
            name="range",
        ),
        sa.CheckConstraint("approval_status IN ('DRAFT','APPROVED')", name="approval"),
        tenant=True,
    )
    table(
        "employee_assessments",
        col("employee_id", sa.Uuid()),
        col("evaluator_id", sa.Uuid(), foreign="users.id"),
        col("period_start", sa.Date()),
        col("period_end", sa.Date()),
        *criteria(),
        col("rubric_version", sa.String(100)),
        col("evidence", sa.Text()),
        col("details", JSONB()),
        sa.UniqueConstraint("company_id", "id"),
        sa.ForeignKeyConstraint(
            ["company_id", "employee_id"], ["employees.company_id", "employees.id"]
        ),
        sa.UniqueConstraint("employee_id", "period_start", "period_end", "rubric_version"),
        sa.CheckConstraint("period_start <= period_end", name="period"),
        sa.CheckConstraint(
            "performance BETWEEN 0 AND 100 AND competency BETWEEN 0 AND 100 AND responsibility BETWEEN 0 AND 100 "
            "AND experience BETWEEN 0 AND 100 AND contribution BETWEEN 0 AND 100",
            name="scores",
        ),
        tenant=True,
        indexes=["employee_id"],
    )
    table(
        "employee_salaries",
        col("employee_id", sa.Uuid()),
        col("effective_date", sa.Date()),
        col("basic_salary", MONEY),
        col("fixed_allowance", MONEY),
        col("variable_allowance", MONEY),
        col("annual_bonus", MONEY),
        col("last_raise_pct", PERCENT, True),
        col("last_review_date", sa.Date(), True),
        sa.ForeignKeyConstraint(
            ["company_id", "employee_id"], ["employees.company_id", "employees.id"]
        ),
        sa.UniqueConstraint("employee_id", "effective_date"),
        sa.CheckConstraint(
            "basic_salary >= 0 AND fixed_allowance >= 0 AND variable_allowance >= 0 AND annual_bonus >= 0",
            name="nonnegative",
        ),
        tenant=True,
        indexes=["employee_id"],
    )
    table(
        "regional_minimum_wages",
        col("region_id", sa.Uuid(), foreign="regions.id"),
        col("sector", sa.String(100), True),
        col("type", sa.String(10)),
        col("amount", MONEY),
        col("year", sa.Integer()),
        col("source_url", sa.Text()),
        col("source_version", sa.String(100)),
        col("verification_status", sa.String(20)),
        col("synthetic", sa.Boolean()),
        *effective(),
        sa.CheckConstraint("amount >= 0", name="amount"),
        sa.CheckConstraint("type IN ('UMP','UMK','UMSK')", name="type"),
        sa.CheckConstraint("verification_status IN ('UNVERIFIED','VERIFIED')", name="verification"),
        sa.CheckConstraint("NOT synthetic OR verification_status = 'UNVERIFIED'", name="synthetic"),
        indexes=["region_id"],
    )
    table(
        "salary_benchmarks",
        col("industry", sa.String(100)),
        col("job_position_id", sa.Uuid(), foreign="job_positions.id"),
        col("job_level_id", sa.Uuid(), foreign="job_levels.id"),
        col("region_id", sa.Uuid(), foreign="regions.id"),
        col("currency", sa.String(3)),
        col("basis", sa.String(40)),
        col("percentile", SCORE),
        col("amount", MONEY),
        col("period", sa.String(100)),
        col("source", sa.Text()),
        col("source_version", sa.String(100)),
        col("sample_size", sa.Integer()),
        col("verification_status", sa.String(20)),
        col("synthetic", sa.Boolean()),
        *effective(),
        sa.CheckConstraint("amount >= 0 AND percentile BETWEEN 0 AND 100", name="values"),
        sa.CheckConstraint("verification_status IN ('UNVERIFIED','VERIFIED')", name="verification"),
        sa.CheckConstraint("NOT synthetic OR verification_status = 'UNVERIFIED'", name="synthetic"),
    )
    op.create_index(
        "ix_benchmark_context",
        "salary_benchmarks",
        ["industry", "job_position_id", "job_level_id", "region_id"],
    )
    table(
        "salary_recommendations",
        col("employee_id", sa.Uuid()),
        col("input_snapshot", JSONB()),
        col("output", JSONB()),
        col("input_version", sa.String(64)),
        col("engine_version", sa.String(50)),
        col("status", sa.String(30)),
        col("created_by", sa.Uuid(), foreign="users.id"),
        col("saved_at", sa.DateTime(timezone=True), True),
        col("version", sa.Integer()),
        sa.ForeignKeyConstraint(
            ["company_id", "employee_id"], ["employees.company_id", "employees.id"]
        ),
        sa.CheckConstraint(
            "status IN ('READY','REVIEW_REQUIRED','INSUFFICIENT_DATA')", name="status"
        ),
        sa.CheckConstraint("version > 0", name="version"),
        tenant=True,
        indexes=["employee_id"],
    )
    table(
        "idempotency_records",
        col("actor_id", sa.Uuid(), foreign="users.id"),
        col("operation", sa.String(150)),
        col("key", sa.String(100)),
        col("request_hash", sa.String(64)),
        col("response", JSONB(), True),
        sa.UniqueConstraint("company_id", "actor_id", "operation", "key"),
        tenant=True,
    )
    table(
        "audit_logs",
        col("actor_id", sa.Uuid(), foreign="users.id"),
        col("company_id", sa.Uuid(), True, "companies.id"),
        col("action", sa.String(100)),
        col("entity", sa.String(100)),
        col("entity_id", sa.Uuid()),
        col("request_id", sa.String(100)),
        col("change_metadata", JSONB()),
        indexes=["company_id", "request_id"],
    )
    op.execute("""
        CREATE FUNCTION ecis_reject_history_change() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Historical records are append-only' USING ERRCODE = '23514';
        END $$;
    """)
    for name in (
        "company_financials",
        "company_locations",
        "compensation_policies",
        "salary_grades",
        "employee_assessments",
        "employee_salaries",
        "scoring_weights",
        "regional_minimum_wages",
        "salary_benchmarks",
        "wage_rules",
        "audit_logs",
        "regions",
        "industries",
        "job_positions",
        "job_levels",
    ):
        op.execute(f"""
            CREATE TRIGGER {name}_immutable BEFORE UPDATE OR DELETE ON {name}
            FOR EACH ROW EXECUTE FUNCTION ecis_reject_history_change()
        """)
    op.execute("""
        CREATE FUNCTION ecis_protect_recommendation() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF OLD.saved_at IS NOT NULL OR TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'Recommendation is immutable' USING ERRCODE = '23514';
            END IF;
            IF NEW.input_snapshot IS DISTINCT FROM OLD.input_snapshot
               OR NEW.output IS DISTINCT FROM OLD.output
               OR NEW.company_id <> OLD.company_id OR NEW.employee_id <> OLD.employee_id
               OR NEW.input_version <> OLD.input_version OR NEW.engine_version <> OLD.engine_version
               OR NEW.status <> OLD.status OR NEW.created_by <> OLD.created_by
               OR NEW.created_at <> OLD.created_at OR NEW.id <> OLD.id
               OR NEW.version <> OLD.version + 1 OR NEW.saved_at IS NULL THEN
                RAISE EXCEPTION 'Only versioned finalization is allowed' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END $$;
        CREATE TRIGGER recommendations_immutable BEFORE UPDATE OR DELETE ON salary_recommendations
        FOR EACH ROW EXECUTE FUNCTION ecis_protect_recommendation();
    """)


def downgrade():
    for name in (
        "audit_logs",
        "idempotency_records",
        "salary_recommendations",
        "salary_benchmarks",
        "regional_minimum_wages",
        "employee_salaries",
        "employee_assessments",
        "scoring_weights",
        "employees",
        "salary_grades",
        "compensation_policies",
        "wage_rules",
        "company_financials",
        "company_locations",
        "job_levels",
        "job_positions",
        "industries",
        "regions",
        "memberships",
        "companies",
        "users",
    ):
        op.drop_table(name)
    op.execute("DROP FUNCTION ecis_protect_recommendation()")
    op.execute("DROP FUNCTION ecis_reject_history_change()")
