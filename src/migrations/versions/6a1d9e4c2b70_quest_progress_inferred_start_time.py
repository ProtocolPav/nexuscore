"""quest-progress-inferred-start-time

A quest progress' start time is now read from its objectives (the first objective's
start time), so the stored column is dropped. The quest-level `pending` status is
retired with it: a quest is `active` from accept until it finishes, and "not started"
means no objective has started yet.

Revision ID: 6a1d9e4c2b70
Revises: 4b7e2f9a1c63
Create Date: 2026-12-21 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = '6a1d9e4c2b70'
down_revision: Union[str, Sequence[str], None] = '4b7e2f9a1c63'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        UPDATE quests_v3.quest_progress
        SET status = 'active'
        WHERE status = 'pending';
    """)

    op.execute("""
        ALTER TABLE quests_v3.quest_progress
        ALTER COLUMN status SET DEFAULT 'active';
    """)

    op.execute("""
        ALTER TABLE quests_v3.quest_progress
        DROP COLUMN start_time;
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE quests_v3.quest_progress
        ADD COLUMN start_time timestamptz NULL;
    """)

    op.execute("""
        UPDATE quests_v3.quest_progress qp
        SET start_time = first_objective.start_time
        FROM (
            SELECT progress_id, MIN(start_time) AS start_time
            FROM quests_v3.objective_progress
            GROUP BY progress_id
        ) first_objective
        WHERE first_objective.progress_id = qp.progress_id;
    """)

    op.execute("""
        ALTER TABLE quests_v3.quest_progress
        ALTER COLUMN status SET DEFAULT 'pending';
    """)
