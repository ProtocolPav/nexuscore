"""reward-statistics-indexes

Revision ID: e8a3c5f17b42
Revises: d41f8b2c6e17
Create Date: 2026-12-05 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'e8a3c5f17b42'
down_revision: Union[str, Sequence[str], None] = 'd41f8b2c6e17'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Reward statistics join rewards to completed objective progress by objective_id.
    # The objective_progress primary key starts with progress_id, so it cannot serve that join.
    op.execute("""
        CREATE INDEX IF NOT EXISTS objective_progress_completed_objective_idx
        ON quests_v3.objective_progress (objective_id, end_time)
        WHERE status = 'completed';
    """)

    op.execute("""
        CREATE INDEX IF NOT EXISTS reward_objective_idx
        ON quests_v3.reward (objective_id);
    """)


def downgrade():
    op.execute("DROP INDEX IF EXISTS quests_v3.reward_objective_idx;")
    op.execute("DROP INDEX IF EXISTS quests_v3.objective_progress_completed_objective_idx;")
