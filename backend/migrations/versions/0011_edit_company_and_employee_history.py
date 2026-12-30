"""Allow explicit updates and hard deletes for editable history resources."""

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

TABLES = (
    "company_locations",
    "salary_grades",
    "scoring_weights",
    "employee_assessments",
    "employee_salaries",
)


def upgrade():
    for table in TABLES:
        op.execute(f"DROP TRIGGER IF EXISTS {table}_immutable ON {table}")


def downgrade():
    for table in TABLES:
        op.execute(f"""
            CREATE TRIGGER {table}_immutable
            BEFORE UPDATE OR DELETE ON {table}
            FOR EACH ROW EXECUTE FUNCTION ecis_reject_history_change()
        """)
