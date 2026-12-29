"""Auto-verify non-synthetic minimum wage references."""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        sa.text(
            """
            DO $$
            DECLARE
                was_enabled boolean;
            BEGIN
                SELECT tgenabled <> 'D'
                INTO was_enabled
                FROM pg_trigger
                WHERE tgrelid = 'regional_minimum_wages'::regclass
                  AND tgname = 'regional_minimum_wages_immutable';

                IF was_enabled THEN
                    ALTER TABLE regional_minimum_wages
                    DISABLE TRIGGER regional_minimum_wages_immutable;
                END IF;

                UPDATE regional_minimum_wages
                SET verification_status = 'VERIFIED'
                WHERE synthetic = false
                  AND verification_status = 'UNVERIFIED';

                IF was_enabled THEN
                    ALTER TABLE regional_minimum_wages
                    ENABLE TRIGGER regional_minimum_wages_immutable;
                END IF;
            END $$;
            """
        )
    )


def downgrade():
    pass
