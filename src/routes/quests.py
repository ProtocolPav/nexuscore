from typing import Annotated

from fastapi import APIRouter, Query, Security, Depends, status

from src.dependencies.auth import get_guild_client
from src.dependencies.services import get_quest_service
from src.models.auth import TokenPayload, Scope

from src.models.quests.quest import QuestIn, QuestOut, QuestQuery, QuestUpdate
from src.models.quests.quest_statistics import QuestStatisticsOut
from src.models.quests.reward_statistics import RewardStatisticsOut, RewardStatisticsQuery
from src.services.quest import QuestService

quests_router = APIRouter(prefix='/guilds/me/quests', tags=['Quests'])


@quests_router.post('', status_code=status.HTTP_201_CREATED)
async def create_quest(
        body: QuestIn,
        auth: TokenPayload = Security(get_guild_client, scopes=[Scope.GUILDS_QUESTS_WRITE]),
        service: QuestService = Depends(get_quest_service),
) -> QuestOut:
    """
    Create New Quest

    Creates a new quest based on the information provided.
    Some fields are optional and can be `null` while others are required.
    Check the schema for more info on that.
    """
    return await service.new(auth.guild_id, body)


@quests_router.get('')
async def list_quests(
        filter_query: Annotated[QuestQuery, Query()],
        auth: TokenPayload = Security(get_guild_client, scopes=[Scope.GUILDS_QUESTS_READ]),
        service: QuestService = Depends(get_quest_service),
) -> list[QuestOut]:
    """
    Get a list of Quests
    """
    return await service.get_all(auth.guild_id, filter_query)


@quests_router.get('/rewards/statistics')
async def get_reward_statistics(
        filter_query: Annotated[RewardStatisticsQuery, Query()],
        auth: TokenPayload = Security(get_guild_client, scopes=[Scope.GUILDS_QUESTS_READ]),
        service: QuestService = Depends(get_quest_service),
) -> RewardStatisticsOut:
    """
    Get Reward Statistics

    Returns how much of each reward (every item, plus Nugs) players have received from quests:
    all time, in a recent window, against a baseline of earlier windows, and per week.
    A reward counts as given when the objective it belongs to was completed.

    Also returns how large Nugs rewards usually are, per objective and per quest type.
    Useful when choosing rewards, so admins can avoid ones that have been handed out a lot lately.
    """
    return await service.get_reward_statistics(auth.guild_id, filter_query)


# Must come after /rewards/statistics, which /{quest_id}/statistics would otherwise capture
@quests_router.get('/{quest_id}')
async def get_quest(
        quest_id: int,
        auth: TokenPayload = Security(get_guild_client, scopes=[Scope.GUILDS_QUESTS_READ]),
        service: QuestService = Depends(get_quest_service)
) -> QuestOut:
    """
    Get Quest

    Returns a specific quest, objectives and rewards
    """
    return await service.get(auth.guild_id, quest_id)


@quests_router.get('/{quest_id}/statistics')
async def get_quest_statistics(
        quest_id: int,
        auth: TokenPayload = Security(get_guild_client, scopes=[Scope.GUILDS_QUESTS_READ]),
        service: QuestService = Depends(get_quest_service),
) -> QuestStatisticsOut:
    """
    Get Quest Statistics

    Returns aggregated statistics for a specific quest, including funnel data,
    completion timing, per-objective drop-off analysis, and daily activity.
    Useful for quest admins to analyse difficulty, engagement, and player behaviour.
    """
    return await service.get_statistics(auth.guild_id, quest_id)


@quests_router.patch('/{quest_id}')
@quests_router.put('/{quest_id}')
async def partial_update_quest(
        quest_id: int,
        body: QuestUpdate,
        auth: TokenPayload = Security(get_guild_client, scopes=[Scope.GUILDS_QUESTS_WRITE]),
        service: QuestService = Depends(get_quest_service),
) -> QuestOut:
    """
    Updates quest details and/or objectives. Objectives and rewards are additive-only:
    include an `objective_id`/`reward_id` to update an existing entry, or omit it to create a new one.
    Existing objectives and rewards not present in the payload are left untouched.

    An `objective_id` must belong to this quest and a `reward_id` to its objective.
    Otherwise this returns a 404 and saves nothing.
    """
    return await service.update(auth.guild_id, quest_id, body)
