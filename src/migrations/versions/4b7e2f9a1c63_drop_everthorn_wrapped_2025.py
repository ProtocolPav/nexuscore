"""drop-everthorn-wrapped-2025

Drops users.everthorn_wrapped_2025, the 2025 year-in-review snapshot, which is no
longer used. It was made by hand outside the migrations, as a materialized view, and
migration 9d3f1a7c2e54 turns it into a plain table, so either kind is dropped.

The data cannot be brought back: the downgrade does nothing.

Revision ID: 4b7e2f9a1c63
Revises: 9d3f1a7c2e54
Create Date: 2026-12-20 01:15:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = '4b7e2f9a1c63'
down_revision: Union[str, Sequence[str], None] = '9d3f1a7c2e54'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
            CASE (
                SELECT c.relkind FROM pg_class c
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'users' AND c.relname = 'everthorn_wrapped_2025'
            )
                WHEN 'r' THEN DROP TABLE users.everthorn_wrapped_2025;
                WHEN 'm' THEN DROP MATERIALIZED VIEW users.everthorn_wrapped_2025;
                ELSE NULL;
            END CASE;
        END
        $$
    """)


def downgrade() -> None:
    # The dropped snapshot cannot be restored
    pass
