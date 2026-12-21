import json
from datetime import datetime, date

from pydantic import BaseModel, Field

from src.dependencies.database import Database
from src.models.discord import DiscordID
from src.models.quests.daily import DAILY_QUEST_TYPE


class LeaderboardEntry(BaseModel):
    value: float | int = Field(description="The value of the leaderboard, if it's playtime then it is seconds, etc.")
    thorny_id: int
    discord_id: DiscordID = Field(description="The Discord user ID", examples=["123456789012345678"])


class LeaderboardModel(BaseModel):
    leaderboard: list[LeaderboardEntry]

    @classmethod
    async def fetch_playtime(cls, db: Database, month_start: date, guild_id: int) -> "LeaderboardModel":
        if month_start.month % 12 + 1 == 1:
            year = month_start.year + 1
        else:
            year = month_start.year

        month_end = datetime(year=year, month=month_start.month % 12 + 1, day=1)
        data = await db.fetchrow("""
                    with t as (
                    select extract(epoch from sum(playtime)) as playtime, sv.thorny_id, u.user_id from events.sessions_view sv 
                    inner join users."user" u 
                    on u.thorny_id = sv.thorny_id 
                    where sv.connect_time between $1 and $2
                    and u.active = true
                    and u.guild_id = $3
                    group by sv.thorny_id, u.user_id
                    order by playtime desc
                    )

                    select coalesce(
                        (
                        select json_agg(json_build_object('value', t.playtime,
                                                          'thorny_id', t.thorny_id,
                                                          'discord_id', t.user_id))
                        from t
                        ),
                        '[]'::json
                    ) as leaderboard
                    """, month_start, month_end, guild_id)

        return cls(**{'leaderboard': json.loads(data['leaderboard'])})

    @classmethod
    async def fetch_currency(cls, db: Database, guild_id: int) -> "LeaderboardModel":
        data = await db.fetchrow("""
                                        with t as (
                                            select thorny_id, user_id, balance
                                            from users."user"
                                            where guild_id = $1
                                            and active = true
                                            order by balance desc
                                        )
                                        
                                        select coalesce(
                                            (
                                            select
                                            json_agg(json_build_object('thorny_id', t.thorny_id,
                                                                       'discord_id', t.user_id,
                                                                       'value', t.balance))
                                            from t
                                            ),
                                            '[]'::json
                                        ) as leaderboard
                                      """,
                                      guild_id)

        return cls(**{'leaderboard': json.loads(data['leaderboard'])})

    @classmethod
    async def fetch_levels(cls, db: Database, guild_id: int) -> "LeaderboardModel":
        data = await db.fetchrow("""
                                        with t as (
                                            select thorny_id, user_id, level
                                            from users."user"
                                            where guild_id = $1
                                            and active = true
                                            order by level desc
                                        )

                                        select coalesce(
                                            (
                                            select
                                            json_agg(json_build_object('thorny_id', t.thorny_id,
                                                                       'discord_id', t.user_id,
                                                                       'value', t.level))
                                            from t
                                            ),
                                            '[]'::json
                                        ) as leaderboard
                                      """,
                                      guild_id)

        return cls(**{'leaderboard': json.loads(data['leaderboard'])})

    @classmethod
    async def fetch_quests(cls, db: Database, guild_id: int) -> "LeaderboardModel":
        data = await db.fetchrow("""
                                        with t as (
                                            select u.thorny_id, u.user_id, count(q.status) as quests_count
                                            from users."user" u
                                            inner join quests_v3.quest_progress q on q.thorny_id = u.thorny_id
                                            inner join quests_v3.quest qu on qu.quest_id = q.quest_id
                                            where u.guild_id = $1
                                            and q.status = 'completed'
                                            and qu.quest_type <> $2  -- daily quests count towards streaks instead
                                            and u.active = true
                                            group by u.thorny_id
                                            order by quests_count desc
                                        )

                                        select coalesce(
                                            (
                                            select
                                            json_agg(json_build_object('thorny_id', t.thorny_id,
                                                                       'discord_id', t.user_id,
                                                                       'value', t.quests_count))
                                            from t
                                            ),
                                            '[]'::json
                                        ) as leaderboard
                                      """,
                                      guild_id, DAILY_QUEST_TYPE)

        return cls(**{'leaderboard': json.loads(data['leaderboard'])})

    @classmethod
    def doc_schema(cls):
        return cls.model_json_schema(ref_template="#/components/schemas/{model}")