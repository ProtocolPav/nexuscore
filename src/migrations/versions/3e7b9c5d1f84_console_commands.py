"""console-commands

A permanent record of the commands sent through the website's server console. A trigger
keeps the entries as they are: a command only gets its result, once, and nothing is deleted.

Revision ID: 3e7b9c5d1f84
Revises: 6a1d9e4c2b70
Create Date: 2026-12-31 13:00:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = '3e7b9c5d1f84'
down_revision: Union[str, Sequence[str], None] = '6a1d9e4c2b70'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE events.console_commands (
            id bigserial NOT NULL,
            guild_id int8 NOT NULL,
            "time" timestamptz DEFAULT now() NOT NULL,
            discord_id int8 NOT NULL,
            thorny_id int8 NULL,
            command text NOT NULL,
            status text DEFAULT 'pending' NOT NULL,
            error text NULL,
            CONSTRAINT console_commands_pk PRIMARY KEY (id),
            CONSTRAINT console_commands_guild_fk FOREIGN KEY (guild_id) REFERENCES guilds.guild(guild_id),
            CONSTRAINT console_commands_user_fk FOREIGN KEY (thorny_id) REFERENCES users."user"(thorny_id),
            CONSTRAINT console_commands_status_check
                CHECK (status IN ('pending', 'sent', 'rejected', 'failed', 'unknown'))
        );
    """)

    op.execute("CREATE INDEX console_commands_guild_id_idx ON events.console_commands USING btree (guild_id, id);")

    op.execute("""
        CREATE FUNCTION events.keep_console_commands() RETURNS trigger AS $$
        BEGIN
            IF TG_OP = 'UPDATE' THEN
                IF OLD.status = 'pending' AND NEW.status IN ('sent', 'failed', 'unknown')
                    AND (NEW.id, NEW.guild_id, NEW."time", NEW.discord_id, NEW.thorny_id, NEW.command)
                        IS NOT DISTINCT FROM
                        (OLD.id, OLD.guild_id, OLD."time", OLD.discord_id, OLD.thorny_id, OLD.command)
                THEN
                    RETURN NEW;
                END IF;
            END IF;
            RAISE EXCEPTION 'Console commands are a permanent record and can''t be changed or deleted';
        END;
        $$ LANGUAGE plpgsql;
    """)

    op.execute("""
        CREATE TRIGGER console_commands_keep_rows
        BEFORE UPDATE OR DELETE ON events.console_commands
        FOR EACH ROW EXECUTE FUNCTION events.keep_console_commands();
    """)

    op.execute("""
        CREATE TRIGGER console_commands_keep_table
        BEFORE TRUNCATE ON events.console_commands
        FOR EACH STATEMENT EXECUTE FUNCTION events.keep_console_commands();
    """)


def downgrade() -> None:
    op.execute("DROP TABLE events.console_commands;")
    op.execute("DROP FUNCTION events.keep_console_commands();")
