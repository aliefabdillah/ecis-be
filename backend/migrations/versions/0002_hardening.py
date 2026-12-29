"""Reference validation, selection indexes and restricted administrator provisioning."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

CHECKS = {
    "wage_rules": {
        "verification": "verification_status IN ('UNVERIFIED','VERIFIED')",
        "synthetic": "NOT synthetic OR verification_status = 'UNVERIFIED'",
        "conditions": (
            "min_weekly_hours >= 0 AND min_weekly_hours <= max_weekly_hours "
            "AND max_weekly_hours <= 168 AND min_tenure_months >= 0 "
            "AND (max_tenure_months IS NULL OR max_tenure_months >= min_tenure_months)"
        ),
    },
    "compensation_policies": {
        "formula": "placement_formula = 'LINEAR'",
        "proration": "proration IN ('UNCONFIGURED','FULL_MONTHS')",
        "values": (
            "lower_percentile >= 0 AND upper_percentile <= 100 "
            "AND (annual_raise_budget IS NULL OR annual_raise_budget >= 0) "
            "AND (internal_minimum IS NULL OR internal_minimum >= 0)"
        ),
    },
    "salary_benchmarks": {"sample_size": "sample_size > 0"},
}


def upgrade():
    op.alter_column("users", "is_platform_admin", server_default=sa.false())
    for table, constraints in CHECKS.items():
        for name, expression in constraints.items():
            op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, expression)
    op.create_index(
        "ix_weights_scope_effective",
        "scoring_weights",
        ["company_id", "job_position_id", "effective_start"],
    )
    op.create_index(
        "ix_wages_scope_effective",
        "regional_minimum_wages",
        ["region_id", "type", "effective_start"],
    )


def downgrade():
    op.drop_index("ix_wages_scope_effective", table_name="regional_minimum_wages")
    op.drop_index("ix_weights_scope_effective", table_name="scoring_weights")
    for table, constraints in CHECKS.items():
        for name in constraints:
            op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
    op.alter_column("users", "is_platform_admin", server_default=None)
