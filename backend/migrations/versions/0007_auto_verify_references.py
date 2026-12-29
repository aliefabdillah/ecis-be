"""Auto-verify non-synthetic wage rules and salary benchmarks."""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def _verify_existing(table: str, trigger: str):
    op.execute(
        sa.text(
            f"""
            DO $$
            DECLARE
                was_enabled boolean;
            BEGIN
                SELECT tgenabled <> 'D'
                INTO was_enabled
                FROM pg_trigger
                WHERE tgrelid = '{table}'::regclass
                  AND tgname = '{trigger}';

                IF was_enabled THEN
                    ALTER TABLE {table} DISABLE TRIGGER {trigger};
                END IF;

                UPDATE {table}
                SET verification_status = 'VERIFIED'
                WHERE synthetic = false
                  AND verification_status = 'UNVERIFIED';

                IF was_enabled THEN
                    ALTER TABLE {table} ENABLE TRIGGER {trigger};
                END IF;
            END $$;
            """
        )
    )


def upgrade():
    _verify_existing("wage_rules", "wage_rules_immutable")
    _verify_existing("salary_benchmarks", "salary_benchmarks_immutable")


def downgrade():
    pass
