"""rollback-attempts

Revision ID: b5e1c8f37a92
Revises: f2c6a9d4b813
Create Date: 2026-12-19 18:00:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'b5e1c8f37a92'
down_revision: Union[str, Sequence[str], None] = 'f2c6a9d4b813'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Failed computations in a row, for backing off retries
    op.execute("""
        ALTER TABLE rollback.player_year
        ADD COLUMN attempts int4 DEFAULT 0 NOT NULL;
    """)


def downgrade():
    op.execute("""
        ALTER TABLE rollback.player_year
        DROP COLUMN attempts;
    """)
