"""rollback

Revision ID: f2c6a9d4b813
Revises: e8a3c5f17b42
Create Date: 2026-12-19 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'f2c6a9d4b813'
down_revision: Union[str, Sequence[str], None] = 'e8a3c5f17b42'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS rollback;")

    # A player's computed year in review, and where its computation is at
    op.execute("""
        CREATE TABLE rollback.player_year (
            thorny_id int8 NOT NULL,
            "year" int4 NOT NULL,
            guild_id int8 NOT NULL,
            status text DEFAULT 'queued' NOT NULL,
            progress real DEFAULT 0 NOT NULL,
            error text NULL,
            data jsonb NULL,
            title jsonb NULL,
            banner jsonb NULL,
            hidden text[] DEFAULT '{}' NOT NULL,
            data_until date NULL,
            computed_at timestamptz NULL,
            version int4 DEFAULT 0 NOT NULL,
            CONSTRAINT player_year_pk PRIMARY KEY (thorny_id, "year"),
            CONSTRAINT player_year_user_fk FOREIGN KEY (thorny_id) REFERENCES users."user"(thorny_id),
            CONSTRAINT player_year_guild_fk FOREIGN KEY (guild_id) REFERENCES guilds.guild(guild_id),
            CONSTRAINT player_year_status_check CHECK (status IN ('queued', 'computing', 'ready', 'failed'))
        );
    """)

    op.execute("""
        CREATE INDEX player_year_guild_year_status_idx
        ON rollback.player_year (guild_id, "year", status);
    """)

    # The per-player metrics of everyone in a guild, which titles and percentiles are ranked against
    op.execute("""
        CREATE TABLE rollback.server_year (
            guild_id int8 NOT NULL,
            "year" int4 NOT NULL,
            data_until date NOT NULL,
            version int4 NOT NULL,
            data jsonb NOT NULL,
            computed_at timestamptz DEFAULT now() NOT NULL,
            CONSTRAINT server_year_pk PRIMARY KEY (guild_id, "year"),
            CONSTRAINT server_year_guild_fk FOREIGN KEY (guild_id) REFERENCES guilds.guild(guild_id)
        );
    """)

    # When a player opened, finished and shared their Rollback
    op.execute("""
        CREATE TABLE rollback.view (
            thorny_id int8 NOT NULL,
            "year" int4 NOT NULL,
            opened_at timestamptz NULL,
            completed_at timestamptz NULL,
            shared_at timestamptz NULL,
            CONSTRAINT view_pk PRIMARY KEY (thorny_id, "year"),
            CONSTRAINT view_user_fk FOREIGN KEY (thorny_id) REFERENCES users."user"(thorny_id)
        );
    """)

    # Every Rollback query filters a player's interactions by time. Built
    # concurrently so the server can keep logging interactions meanwhile.
    with op.get_context().autocommit_block():
        op.execute("""
            CREATE INDEX CONCURRENTLY IF NOT EXISTS interactions_thorny_time_idx
            ON events.interactions (thorny_id, "time");
        """)


def downgrade():
    with op.get_context().autocommit_block():
        op.execute("DROP INDEX CONCURRENTLY IF EXISTS events.interactions_thorny_time_idx;")
    op.execute("DROP TABLE rollback.view;")
    op.execute("DROP TABLE rollback.server_year;")
    op.execute("DROP TABLE rollback.player_year;")
    op.execute("DROP SCHEMA rollback;")
