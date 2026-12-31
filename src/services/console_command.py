from opentelemetry import trace

from src.errors import BadRequest, CommandFinished, NotFound
from src.models.guilds.console_command import (
    ConsoleCommandDB,
    ConsoleCommandIn,
    ConsoleCommandOut,
    ConsoleCommandQuery,
    ConsoleCommandResultIn,
)
from src.repositories.console_command import ConsoleCommandRepository
from src.repositories.user import UserRepository
from src.utils.pagination import PaginatedList, decode_cursor, paginate, query_fingerprint
from src.utils.tracing import traced

# Who may send commands, the same roles that open the website's admin panel
CONSOLE_ROLES = ("Owner", "Community Manager")


class ConsoleCommandService:
    def __init__(self, command_repo: ConsoleCommandRepository, user_repo: UserRepository):
        self.command_repo = command_repo
        self.user_repo = user_repo

    @staticmethod
    def _to_out(command: ConsoleCommandDB) -> ConsoleCommandOut:
        return ConsoleCommandOut(**command.model_dump(exclude={"guild_id"}))

    @traced
    async def new(self, guild_id: int, model: ConsoleCommandIn) -> ConsoleCommandOut:
        """Logs a command before it is sent, or as rejected when they aren't allowed to send it."""
        trace.get_current_span().set_attribute("guild.id", guild_id)

        try:
            user = await self.user_repo.fetch_by_discord_id(guild_id, model.discord_id)
        except NotFound:
            user = None

        allowed = user is not None and user.role in CONSOLE_ROLES
        command = await self.command_repo.create(
            guild_id, model, user.thorny_id if user else None, "pending" if allowed else "rejected"
        )
        return self._to_out(command)

    @traced
    async def finish(self, guild_id: int, command_id: int, model: ConsoleCommandResultIn) -> ConsoleCommandOut:
        trace.get_current_span().set_attribute("guild.id", guild_id)

        finished = await self.command_repo.finish(guild_id, command_id, model.status, model.error)
        if finished is None:
            # Raises a 404 when there is no such command in this guild
            command = await self.command_repo.fetch(guild_id, command_id)
            raise CommandFinished(command.status)

        return self._to_out(finished)

    @traced
    async def list(self, guild_id: int, query: ConsoleCommandQuery) -> PaginatedList[ConsoleCommandOut]:
        trace.get_current_span().set_attribute("guild.id", guild_id)

        if query.after and query.before and query.after > query.before:
            raise BadRequest("The time range is empty: the lower bound is above the upper bound.")

        before_id = None
        if query.cursor:
            values = decode_cursor(query.cursor, query_fingerprint(query))
            if len(values) != 1 or not isinstance(values[0], int):
                raise BadRequest("The cursor is not valid. Start again without a cursor.")
            before_id = values[0]

        rows, total = await self.command_repo.fetch_page(guild_id, query, before_id)
        return paginate([self._to_out(row) for row in rows], query, total, lambda command: [command.id])
