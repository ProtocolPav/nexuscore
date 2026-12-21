from typing import Optional

from fastapi import APIRouter, Query, status, Security, Depends

from src.dependencies.auth import get_guild_client
from src.dependencies.services import get_daily_quest_service, get_quest_progress_service
from src.models.auth import TokenPayload, Scope

from src.models.quests.quest_progress import QuestProgressIn, QuestProgressOut, QuestProgressUpdate
from src.services.daily_quest import DailyQuestService
from src.services.quest_progress import QuestProgressService

quest_progress_router = APIRouter(prefix='/guilds/me/quests/progress', tags=['Quests'])

QuestTypeQuery = Query(
    default=None,
    description="The quest type to look for, e.g. `daily`. "
                "When omitted, daily quests are excluded and the user's regular quest is used.",
    examples=["daily"],
)


@quest_progress_router.post('', status_code=status.HTTP_201_CREATED)
async def create_quest_progress(
        body: QuestProgressIn,
        auth: TokenPayload = Security(get_guild_client, scopes=[Scope.GUILDS_QUESTS_WRITE]),
        service: QuestProgressService = Depends(get_quest_progress_service)
) -> QuestProgressOut:
    """
    Create New Quest Progress

    Adds a new quest to a user, tracking their progress.
    The progress is `active` and every objective starts `pending`: the game client starts
    the first objective (setting its `start_time`) once the player is actually playing.
    The quest's `start_time` is the first objective's, so it stays null until then.

    Quests can only be accepted while they are running, and daily quests only once per user.
    """
    return await service.new(auth.guild_id, body)


@quest_progress_router.get('/user/{thorny_id}')
async def list_quest_progress(
        thorny_id: int,
        _: TokenPayload = Security(get_guild_client, scopes=[Scope.GUILDS_QUESTS_READ]),
        service: QuestProgressService = Depends(get_quest_progress_service)
) -> list[QuestProgressOut]:
    """
    Get All User's Quest Progress

    Returns all quest progress belonging to a user
    """
    return await service.get_all_users_progress(thorny_id)


@quest_progress_router.get('/user/{thorny_id}/active')
async def get_active_quest_progress(
        thorny_id: int,
        quest_type: Optional[str] = QuestTypeQuery,
        _: TokenPayload = Security(get_guild_client, scopes=[Scope.GUILDS_QUESTS_READ]),
        service: QuestProgressService = Depends(get_quest_progress_service)
) -> QuestProgressOut:
    """
    Get User's Active Quest

    Returns the user's currently active quest.
    By default this is their regular (accepted) quest. Use `?quest_type=daily`
    to get their active daily quest instead.
    """
    return await service.get_active(thorny_id, quest_type)


@quest_progress_router.delete('/user/{thorny_id}/active', status_code=status.HTTP_204_NO_CONTENT)
async def abandon_active_quest_progress(
        thorny_id: int,
        quest_type: Optional[str] = QuestTypeQuery,
        _: TokenPayload = Security(get_guild_client, scopes=[Scope.GUILDS_QUESTS_WRITE]),
        service: QuestProgressService = Depends(get_quest_progress_service)
):
    """
    Abandon User's Active Quest

    Use this when the player chooses to drop their quest.
    Marks the active quest and the objective the player was on as `abandoned`.
    Objectives the player never reached stay `pending`.
    Use `?quest_type=daily` to abandon the active daily quest instead.

    To record a genuine failure (e.g. the player died), update the progress
    with status `failed` instead.
    """
    await service.mark_abandoned(thorny_id, quest_type)


@quest_progress_router.post('/user/{thorny_id}/daily')
async def accept_daily_quest(
        thorny_id: int,
        auth: TokenPayload = Security(get_guild_client, scopes=[Scope.GUILDS_QUESTS_WRITE]),
        service: DailyQuestService = Depends(get_daily_quest_service)
) -> QuestProgressOut:
    """
    Accept Daily Quest

    Returns the user's current daily quest progress, accepting today's daily if needed.
    Players have one daily at a time: while consecutive dailies overlap, an unfinished
    daily from the previous day is returned until it is finished or expires. After that,
    today's daily is accepted.

    Safe to call repeatedly: if the user already accepted today's daily, their existing
    progress is returned, whatever its status (active, completed, failed or abandoned).
    Clients should call this when a player joins, and again when their daily finishes.

    A newly accepted daily has every objective `pending`, as with any other quest:
    the game client starts the first one.
    """
    return await service.accept_current(auth.guild_id, thorny_id)


@quest_progress_router.put('/{progress_id}')
@quest_progress_router.patch('/{progress_id}')
async def partial_update_quest_progress(
        progress_id: int,
        body: QuestProgressUpdate,
        _: TokenPayload = Security(get_guild_client, scopes=[Scope.GUILDS_QUESTS_WRITE]),
        service: QuestProgressService = Depends(get_quest_progress_service)
) -> QuestProgressOut:
    """
    Update Specific User's Quest

    Updates a user's quest.
    """
    return await service.update(progress_id, body)
