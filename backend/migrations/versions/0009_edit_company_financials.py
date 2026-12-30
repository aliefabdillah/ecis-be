"""Allow explicit updates and hard deletes for company financial snapshots."""

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("DROP TRIGGER IF EXISTS company_financials_immutable ON company_financials")


def downgrade():
    op.execute("""
        CREATE TRIGGER company_financials_immutable
        BEFORE UPDATE OR DELETE ON company_financials
        FOR EACH ROW EXECUTE FUNCTION ecis_reject_history_change()
    """)
