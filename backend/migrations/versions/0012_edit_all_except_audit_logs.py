"""Allow runtime edits for every application table except audit logs."""

from alembic import op

EDITABLE_HISTORY_TABLES = (
    "regions",
    "industries",
    "job_positions",
    "job_levels",
    "wage_rules",
    "regional_minimum_wages",
    "salary_benchmarks",
)

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade():
    for table in EDITABLE_HISTORY_TABLES:
        op.execute(f"DROP TRIGGER IF EXISTS {table}_immutable ON {table}")
    op.execute("DROP TRIGGER IF EXISTS recommendations_immutable ON salary_recommendations")


def downgrade():
    for table in EDITABLE_HISTORY_TABLES:
        op.execute(f"""
            CREATE TRIGGER {table}_immutable
            BEFORE UPDATE OR DELETE ON {table}
            FOR EACH ROW EXECUTE FUNCTION ecis_reject_history_change()
        """)
    op.execute("""
        CREATE TRIGGER recommendations_immutable
        BEFORE UPDATE OR DELETE ON salary_recommendations
        FOR EACH ROW EXECUTE FUNCTION ecis_protect_recommendation()
    """)
