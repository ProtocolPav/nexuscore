from typing import Annotated

from fastapi import APIRouter, Depends, Path, Security
from fastapi.responses import JSONResponse
from starlette import status

from src.dependencies.auth import get_guild_client
from src.dependencies.services import get_rollback_service

from src.models.auth import TokenPayload, Scope
from src.models.rollback import (
    RollbackPlayerOut,
    RollbackServerOut,
    RollbackStatusOut,
    RollbackViewOut,
    ViewIn,
)

from src.services.rollback import RollbackService

rollback_router = APIRouter(prefix='/guilds/me/rollback', tags=['Rollback'])

Year = Annotated[int, Path(ge=2020, le=2100, description="The year of the Rollback", examples=[2026])]


def _accepted(model: RollbackStatusOut) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_202_ACCEPTED, content=model.model_dump(mode='json'))


@rollback_router.get(
    '/{year}',
    response_model=RollbackServerOut,
    responses={status.HTTP_202_ACCEPTED: {
        'model': RollbackStatusOut,
        'description': "The server baseline is being computed in the background; poll until this returns 200",
    }},
)
async def get_server_rollback(
        year: Year,
        auth: TokenPayload = Security(get_guild_client, scopes=[Scope.GUILDS_READ]),
        service: RollbackService = Depends(get_rollback_service),
):
    """
    The server's year: totals, the busiest day, the top cause of death, how many players
    won each title, and the hall of players who have finished their Rollback.

    The baseline behind it is computed in the background, normally before anyone asks.
    If it is missing or out of date, this returns `202` with its status instead.
    """
    result = await service.get_server(auth.guild_id, year)

    if isinstance(result, RollbackStatusOut):
        return _accepted(result)

    return result


@rollback_router.get(
    '/{year}/users/{thorny_id}',
    response_model=RollbackPlayerOut,
    responses={status.HTTP_202_ACCEPTED: {
        'model': RollbackStatusOut,
        'description': "The Rollback is not ready yet. It has been queued; poll until this returns 200",
    }},
)
async def get_player_rollback(
        year: Year,
        thorny_id: int,
        queue: bool = True,
        auth: TokenPayload = Security(get_guild_client, scopes=[Scope.GUILDS_MEMBERS_READ]),
        service: RollbackService = Depends(get_rollback_service),
):
    """
    The player's Rollback for the year. If it is missing, out of date or failed, it is
    queued for computing and this returns `202` with its status instead.

    With `queue=false` nothing is queued: the last finished Rollback is returned even if it
    is out of date, or `404` if there is none. Use this for public pages.
    """
    result = await service.get_player(auth.guild_id, thorny_id, year, queue=queue)

    if isinstance(result, RollbackStatusOut):
        return _accepted(result)

    return result


@rollback_router.post(
    '/{year}/users/{thorny_id}/compute',
    status_code=status.HTTP_202_ACCEPTED,
)
async def compute_player_rollback(
        year: Year,
        thorny_id: int,
        auth: TokenPayload = Security(get_guild_client, scopes=[Scope.GUILDS_MEMBERS_WRITE]),
        service: RollbackService = Depends(get_rollback_service),
) -> RollbackStatusOut:
    """
    Starts computing the player's Rollback ahead of time, e.g. as soon as they land on the
    website. Only queues it if it is missing, out of date or failed, so it is safe to call often.
    """
    return await service.request_compute(auth.guild_id, thorny_id, year)


@rollback_router.post('/{year}/users/{thorny_id}/view')
async def record_rollback_view(
        year: Year,
        thorny_id: int,
        body: ViewIn,
        auth: TokenPayload = Security(get_guild_client, scopes=[Scope.GUILDS_MEMBERS_WRITE]),
        service: RollbackService = Depends(get_rollback_service),
) -> RollbackViewOut:
    """
    Records when the player first opened, completed or shared their Rollback.
    Each time is only set once; later events of the same kind keep the first time.
    """
    return await service.record_view(auth.guild_id, thorny_id, year, body.event)
