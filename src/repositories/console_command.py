from typing import Optional

from src.dependencies.database import Database
from src.errors import NotFound
from src.models.guilds.console_command import (
    CommandResult,
    CommandStatus,
    ConsoleCommandDB,
    ConsoleCommandIn,
    ConsoleCommandQuery,
)

# When the result never came in, for example because the website restarted halfway, nobody knows what happened
_COLUMNS = """
    id, guild_id, "time", discord_id, thorny_id, command, error,
    CASE WHEN status = 'pending' AND "time" < now() - interval '1 minute' THEN 'unknown' ELSE status END AS status
"""

_FILTERS = """
    guild_id = $1
    AND ($2::int8[] IS NULL OR thorny_id = ANY($2))
    AND ($3::text IS NULL OR position(lower($3) IN lower(command)) > 0)
    AND ($4::timestamptz IS NULL OR "time" >= $4)
    AND ($5::timestamptz IS NULL OR "time" <= $5)
"""


class ConsoleCommandRepository:
    """Entries are permanent: the database refuses to delete them, or to change anything but a pending result."""
    def __init__(self, db: Database):
        self.db = db

    async def create(
            self, guild_id: int, model: ConsoleCommandIn, thorny_id: Optional[int], status: CommandStatus
    ) -> ConsoleCommandDB:
        data = await self.db.fetchrow("""
            INSERT INTO events.console_commands (guild_id, discord_id, thorny_id, command, status)
            VALUES ($1, $2, $3, $4, $5)
            RETURNING *
        """, guild_id, model.discord_id, thorny_id, model.command, status)

        return ConsoleCommandDB.model_validate(dict(data))

    async def fetch(self, guild_id: int, command_id: int) -> ConsoleCommandDB:
        data = await self.db.fetchrow(f"""
            SELECT {_COLUMNS} FROM events.console_commands
            WHERE guild_id = $1
            AND id = $2
        """, guild_id, command_id)

        if not data:
            raise NotFound("Console command")

        return ConsoleCommandDB.model_validate(dict(data))

    async def finish(
            self, guild_id: int, command_id: int, status: CommandResult, error: Optional[str]
    ) -> Optional[ConsoleCommandDB]:
        """Saves the result of a pending command. Returns nothing when there is no such command."""
        data = await self.db.fetchrow("""
            UPDATE events.console_commands
            SET status = $3, error = $4
            WHERE guild_id = $1
            AND id = $2
            AND status = 'pending'
            RETURNING *
        """, guild_id, command_id, status, error)

        return ConsoleCommandDB.model_validate(dict(data)) if data else None

    async def fetch_page(
            self, guild_id: int, query: ConsoleCommandQuery, before_id: Optional[int]
    ) -> tuple[list[ConsoleCommandDB], int]:
        """
        One page of commands, newest first, and how many match in total. Continues below `before_id`.
        Returns up to `limit + 1` rows: the extra one only signals a next page.
        """
        filters = (guild_id, query.thorny_ids, query.search, query.after, query.before)
        total = await self.db.fetchval(f"SELECT count(*) FROM events.console_commands WHERE {_FILTERS}", *filters)
        rows = await self.db.fetch(f"""
            SELECT {_COLUMNS} FROM events.console_commands
            WHERE {_FILTERS}
            AND ($6::int8 IS NULL OR id < $6)
            ORDER BY id DESC
            LIMIT $7
        """, *filters, before_id, query.limit + 1)

        return [ConsoleCommandDB.model_validate(dict(row)) for row in rows], total
