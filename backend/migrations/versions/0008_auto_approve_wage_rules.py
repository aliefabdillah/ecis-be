"""Auto-approve non-synthetic wage rules."""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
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
                WHERE tgrelid = 'wage_rules'::regclass
                  AND tgname = 'wage_rules_immutable';

                IF was_enabled THEN
                    ALTER TABLE wage_rules DISABLE TRIGGER wage_rules_immutable;
                END IF;

                UPDATE wage_rules
                SET
                    verification_status = 'VERIFIED',
                    approval_status = 'APPROVED',
                    approval_reference = COALESCE(
                        NULLIF(approval_reference, ''),
                        'AUTO-APPROVED:' || rule_version
                    )
                WHERE synthetic = false
                  AND (
                      verification_status = 'UNVERIFIED'
                      OR approval_status <> 'APPROVED'
                      OR approval_reference IS NULL
                      OR approval_reference = ''
                  );

                IF was_enabled THEN
                    ALTER TABLE wage_rules ENABLE TRIGGER wage_rules_immutable;
                END IF;
            END $$;
            """
        )
    )


def downgrade():
    pass
