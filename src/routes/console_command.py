from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Security
from starlette import status

from src.dependencies.auth import get_guild_client
from src.dependencies.services import get_console_command_service
from src.models.auth import Scope, TokenPayload
from src.models.guilds.console_command import (
    ConsoleCommandIn,
    ConsoleCommandOut,
    ConsoleCommandQuery,
    ConsoleCommandResultIn,
)
from src.services.console_command import ConsoleCommandService
from src.utils.pagination import PaginatedList

console_commands_router = APIRouter(prefix='/guilds/me/console-commands', tags=['Console commands'])


@console_commands_router.post('', status_code=status.HTTP_201_CREATED)
async def log_console_command(
        body: ConsoleCommandIn,
        auth: TokenPayload = Security(get_guild_client, scopes=[Scope.SERVER_CONSOLE_WRITE]),
        service: ConsoleCommandService = Depends(get_console_command_service),
) -> ConsoleCommandOut:
    """
    Logs a command before it is sent to the server. This doesn't send it.

    Only send it when the status is `pending`, and save the result afterwards. The status is `rejected`
    when this person isn't an Owner or Community Manager. If this request fails, don't send the command.

    `discord_id` must come from a verified sign-in, never from a value the browser can set.
    """
    return await service.new(auth.guild_id, body)


@console_commands_router.post('/{command_id}/result')
async def save_console_command_result(
        command_id: Annotated[int, Path(ge=1, le=2 ** 63 - 1)],
        body: ConsoleCommandResultIn,
        auth: TokenPayload = Security(get_guild_client, scopes=[Scope.SERVER_CONSOLE_WRITE]),
        service: ConsoleCommandService = Depends(get_console_command_service),
) -> ConsoleCommandOut:
    """
    Saves what happened to a `pending` command. A result is final: a second one is refused with a 409.
    """
    return await service.finish(auth.guild_id, command_id, body)


@console_commands_router.get('')
async def list_console_commands(
        filter_query: Annotated[ConsoleCommandQuery, Query()],
        auth: TokenPayload = Security(get_guild_client, scopes=[Scope.SERVER_CONSOLE_READ]),
        service: ConsoleCommandService = Depends(get_console_command_service),
) -> PaginatedList[ConsoleCommandOut]:
    """
    The commands sent through the website's server console, newest first.

    A command that has been waiting for its result for more than a minute is shown as `unknown`.
    """
    return await service.list(auth.guild_id, filter_query)
