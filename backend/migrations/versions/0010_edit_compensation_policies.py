"""Allow explicit updates and hard deletes for compensation policies."""

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        "DROP TRIGGER IF EXISTS compensation_policies_immutable ON compensation_policies"
    )


def downgrade():
    op.execute("""
        CREATE TRIGGER compensation_policies_immutable
        BEFORE UPDATE OR DELETE ON compensation_policies
        FOR EACH ROW EXECUTE FUNCTION ecis_reject_history_change()
    """)
