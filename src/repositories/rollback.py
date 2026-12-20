import json
from datetime import date, datetime
from typing import Optional

from src.dependencies.database import Database
from src.models.rollback import (
    BusiestDayOut,
    CauseCount,
    ChunkCount,
    CrewMateOut,
    DayCount,
    DepthBandOut,
    FirstActionOut,
    FirstQuestOut,
    FurthestOut,
    LongestSessionOut,
    MainHandItemOut,
    MobCount,
    PlayerMetrics,
    ReferenceCount,
    RollbackPlayerDB,
    RollbackServerDB,
    RollbackStatus,
    RollbackViewDB,
    ServerYearData,
    ViewEvent,
)
from src.models.quests.daily import DAILY_QUEST_TYPE

# Interaction types that count as a player doing something in the world
ACTION_TYPES = "('mine', 'place', 'use', 'kill')"
NETHER_DIMENSIONS = "('minecraft:the_nether', 'minecraft:nether')"
END_DIMENSIONS = "('minecraft:the_end', 'minecraft:end')"
OVERWORLD = "'minecraft:overworld'"
# The longest a session can count for when its disconnect is missing
MISSING_DISCONNECT_LIMIT = "'24 hours'"

VIEW_COLUMNS = {
    "opened": "opened_at",
    "completed": "completed_at",
    "shared": "shared_at",
}


def _sessions_sql(player: bool) -> str:
    """
    CTEs `sessions` (every session clipped to the window) and `hours` (each session split
    into UTC clock hours, with the seconds played in each).

    Parameters: $1 guild_id, $2 window start, $3 window end and, if `player`, $4 thorny_id.

    Sessions are built from the connection events themselves, not `events.sessions_view`,
    which pairs a connect with the next disconnect even when another connect comes first,
    so one lost disconnect turned into days of playtime. Here a connect ends at the next
    event: a disconnect ends it there, another connect (its disconnect was lost) ends it
    there too but after at most MISSING_DISCONNECT_LIMIT, and with no next event it is
    still open and runs until now, again for at most MISSING_DISCONNECT_LIMIT.
    """
    player_filter = "AND c.thorny_id = $4" if player else ""

    return f"""
        sessions AS (
            SELECT clipped.thorny_id, clipped.s, clipped.e
            FROM (
                SELECT ev.thorny_id,
                       greatest(ev."time", $2::timestamptz) AS s,
                       least(
                           CASE
                               WHEN ev.next_type = 'disconnect' THEN ev.next_time
                               WHEN ev.next_type = 'connect'
                                   THEN least(ev.next_time, ev."time" + interval {MISSING_DISCONNECT_LIMIT})
                               ELSE least(now(), ev."time" + interval {MISSING_DISCONNECT_LIMIT})
                           END,
                           $3::timestamptz
                       ) AS e
                FROM (
                    SELECT c.thorny_id,
                           c."time",
                           c.type,
                           lead(c.type) OVER w AS next_type,
                           lead(c."time") OVER w AS next_time
                    FROM events.connections c
                    INNER JOIN users."user" u ON u.thorny_id = c.thorny_id
                    WHERE u.guild_id = $1
                    AND c.ignored = false
                    AND c."time" >= $2::timestamptz - interval {MISSING_DISCONNECT_LIMIT}
                    AND c."time" < $3::timestamptz
                    {player_filter}
                    WINDOW w AS (PARTITION BY c.thorny_id ORDER BY c."time", c.connection_id)
                ) ev
                WHERE ev.type = 'connect'
            ) clipped
            WHERE clipped.e > clipped.s
        ),
        hours AS (
            SELECT s.thorny_id,
                   h,
                   extract(epoch FROM least(s.e, h + interval '1 hour') - greatest(s.s, h)) AS seconds
            FROM sessions s
            CROSS JOIN LATERAL generate_series(
                date_trunc('hour', s.s AT TIME ZONE 'UTC') AT TIME ZONE 'UTC',
                s.e,
                interval '1 hour'
            ) AS h
            WHERE s.e > s.s
        )
    """


def _interactions_sql(player: bool) -> str:
    """
    FROM/WHERE for a guild's interactions inside the window, aliased `i`.
    Same parameters as `_sessions_sql`.
    """
    player_filter = "AND i.thorny_id = $4" if player else ""

    return f"""
        FROM events.interactions i
        INNER JOIN users."user" u ON u.thorny_id = i.thorny_id
        WHERE u.guild_id = $1
        AND i."time" >= $2::timestamptz
        AND i."time" < $3::timestamptz
        {player_filter}
    """


class RollbackRepository:
    def __init__(self, db: Database):
        self.db = db

    # ---------- Baseline ----------

    async def fetch_metrics(
            self, guild_id: int, start: datetime, end: datetime, thorny_id: Optional[int] = None
    ) -> list[PlayerMetrics]:
        """
        The ranked metrics of every guild member (players who left included), or of one
        player when `thorny_id` is given. Members with no data come back with zeroes.
        """
        player = thorny_id is not None
        user_filter = "AND u.thorny_id = $4" if player else ""
        quest_filter = "AND qp.thorny_id = $4" if player else ""
        params = [guild_id, start, end] + ([thorny_id] if player else [])
        type_param = f"${len(params) + 1}"

        data = await self.db.fetch(f"""
            WITH {_sessions_sql(player)},
            playtime AS (
                SELECT thorny_id,
                       sum(seconds) AS playtime,
                       sum(seconds) FILTER (
                           WHERE extract(hour FROM h AT TIME ZONE 'UTC') >= 20
                           OR extract(hour FROM h AT TIME ZONE 'UTC') < 4
                       ) AS night_seconds
                FROM hours
                GROUP BY thorny_id
            ),
            actions AS (
                SELECT i.thorny_id,
                       count(*) FILTER (WHERE i.type = 'mine') AS blocks_mined,
                       count(*) FILTER (WHERE i.type = 'place') AS blocks_placed,
                       count(*) FILTER (WHERE i.type = 'kill') AS kills,
                       count(*) FILTER (WHERE i.type = 'die') AS deaths,
                       count(*) FILTER (WHERE i.type IN {ACTION_TYPES}) AS total_actions,
                       count(*) FILTER (
                           WHERE i.type IN {ACTION_TYPES} AND i.dimension IN {NETHER_DIMENSIONS}
                       ) AS nether_actions,
                       count(*) FILTER (
                           WHERE i.type IN {ACTION_TYPES} AND i.dimension IN {END_DIMENSIONS}
                       ) AS end_actions
                {_interactions_sql(player)}
                GROUP BY i.thorny_id
            ),
            chunks AS (
                SELECT c.thorny_id, count(*) AS chunks
                FROM (
                    SELECT DISTINCT i.thorny_id,
                                    i.dimension,
                                    i.coordinates[1]::int >> 4 AS chunk_x,
                                    i.coordinates[3]::int >> 4 AS chunk_z
                    {_interactions_sql(player)}
                    AND i.coordinates[1] IS NOT NULL
                    AND i.coordinates[3] IS NOT NULL
                ) c
                GROUP BY c.thorny_id
            ),
            quests AS (
                SELECT qp.thorny_id, count(*) AS quests_completed
                FROM quests_v3.quest_progress qp
                INNER JOIN quests_v3.quest q ON q.quest_id = qp.quest_id
                INNER JOIN users."user" u ON u.thorny_id = qp.thorny_id
                WHERE u.guild_id = $1
                AND q.guild_id = $1
                AND qp.status = 'completed'
                AND q.quest_type <> {type_param}
                AND qp.end_time >= $2::timestamptz
                AND qp.end_time < $3::timestamptz
                {quest_filter}
                GROUP BY qp.thorny_id
            )
            SELECT u.thorny_id,
                   coalesce(p.playtime, 0)::bigint AS playtime,
                   coalesce(p.night_seconds, 0)::bigint AS night_seconds,
                   coalesce(a.blocks_mined, 0) AS blocks_mined,
                   coalesce(a.blocks_placed, 0) AS blocks_placed,
                   coalesce(c.chunks, 0) AS chunks,
                   coalesce(a.nether_actions, 0) AS nether_actions,
                   coalesce(a.end_actions, 0) AS end_actions,
                   coalesce(a.total_actions, 0) AS total_actions,
                   coalesce(q.quests_completed, 0) AS quests_completed,
                   coalesce(a.kills, 0) AS kills,
                   coalesce(a.deaths, 0) AS deaths
            FROM users."user" u
            LEFT JOIN playtime p ON p.thorny_id = u.thorny_id
            LEFT JOIN actions a ON a.thorny_id = u.thorny_id
            LEFT JOIN chunks c ON c.thorny_id = u.thorny_id
            LEFT JOIN quests q ON q.thorny_id = u.thorny_id
            WHERE u.guild_id = $1
            {user_filter}
        """, *params, DAILY_QUEST_TYPE)

        return [PlayerMetrics.model_validate(dict(row)) for row in data]

    async def fetch_busiest_day(self, guild_id: int, start: datetime, end: datetime) -> Optional[BusiestDayOut]:
        data = await self.db.fetchrow(f"""
            WITH {_sessions_sql(False)}
            SELECT (h AT TIME ZONE 'UTC')::date AS day,
                   count(DISTINCT thorny_id) AS players
            FROM hours
            WHERE seconds > 0
            GROUP BY 1
            ORDER BY players DESC, day
            LIMIT 1
        """, guild_id, start, end)

        return BusiestDayOut(date=data['day'], players=data['players']) if data else None

    async def fetch_top_death_cause(self, guild_id: int, start: datetime, end: datetime) -> Optional[CauseCount]:
        data = await self.db.fetchrow(f"""
            SELECT i.reference AS cause, count(*) AS count
            {_interactions_sql(False)}
            AND i.type = 'die'
            GROUP BY i.reference
            ORDER BY count DESC, cause
            LIMIT 1
        """, guild_id, start, end)

        return CauseCount.model_validate(dict(data)) if data else None

    async def fetch_guild_ids(self) -> list[int]:
        data = await self.db.fetch("""
            SELECT guild_id FROM guilds.guild
            WHERE active = true
        """)

        return [row['guild_id'] for row in data]

    async def fetch_mob_killers(self, guild_id: int, start: datetime, end: datetime) -> dict[str, int]:
        """How many different players killed each mob"""
        data = await self.db.fetch(f"""
            SELECT i.reference AS mob, count(DISTINCT i.thorny_id) AS players
            {_interactions_sql(False)}
            AND i.type = 'kill'
            GROUP BY i.reference
        """, guild_id, start, end)

        return {row['mob']: row['players'] for row in data}

    async def count_projects_created(self, guild_id: int, start: date, until: date) -> int:
        return await self.db.fetchval("""
            SELECT count(*)
            FROM projects.project
            WHERE guild_id = $1
            AND started_on >= $2
            AND started_on <= $3
        """, guild_id, start, until)

    # ---------- Player detail ----------

    async def fetch_first_login(
            self, guild_id: int, start: datetime, end: datetime, thorny_id: int
    ) -> tuple[Optional[datetime], Optional[FirstActionOut]]:
        login = await self.db.fetchval(f"""
            WITH {_sessions_sql(True)}
            SELECT min(s) FROM sessions
        """, guild_id, start, end, thorny_id)

        action = await self.db.fetchrow(f"""
            SELECT i.type, i.reference, i.dimension, i.coordinates
            {_interactions_sql(True)}
            AND i.type IN {ACTION_TYPES}
            ORDER BY i."time"
            LIMIT 1
        """, guild_id, start, end, thorny_id)

        return login, FirstActionOut.model_validate(dict(action)) if action else None

    async def fetch_daily_seconds(self, guild_id: int, start: datetime, end: datetime, thorny_id: int) -> dict[str, int]:
        data = await self.db.fetch(f"""
            WITH {_sessions_sql(True)}
            SELECT (h AT TIME ZONE 'UTC')::date AS day, sum(seconds)::bigint AS seconds
            FROM hours
            GROUP BY 1
            HAVING sum(seconds) > 0
            ORDER BY 1
        """, guild_id, start, end, thorny_id)

        return {row['day'].isoformat(): row['seconds'] for row in data}

    async def fetch_hourly_seconds(self, guild_id: int, start: datetime, end: datetime, thorny_id: int) -> list[int]:
        data = await self.db.fetch(f"""
            WITH {_sessions_sql(True)}
            SELECT extract(hour FROM h AT TIME ZONE 'UTC')::int AS hour, sum(seconds)::bigint AS seconds
            FROM hours
            GROUP BY 1
        """, guild_id, start, end, thorny_id)

        hourly = [0] * 24
        for row in data:
            hourly[row['hour']] = row['seconds']

        return hourly

    async def fetch_session_stats(
            self, guild_id: int, start: datetime, end: datetime, thorny_id: int
    ) -> tuple[int, Optional[LongestSessionOut]]:
        """How many sessions the player had in the window, and their longest one"""
        data = await self.db.fetch(f"""
            WITH {_sessions_sql(True)},
            clipped AS (
                SELECT s, extract(epoch FROM e - s)::bigint AS seconds
                FROM sessions
                WHERE e > s
            )
            SELECT (SELECT count(*) FROM clipped) AS sessions, s, seconds
            FROM clipped
            ORDER BY seconds DESC
            LIMIT 1
        """, guild_id, start, end, thorny_id)

        if not data:
            return 0, None

        row = data[0]
        return row['sessions'], LongestSessionOut(start=row['s'], seconds=row['seconds'])

    async def fetch_mined(
            self, guild_id: int, start: datetime, end: datetime, thorny_id: int
    ) -> tuple[list[ReferenceCount], list[ReferenceCount]]:
        """The player's top 10 mined blocks, and every ore they mined"""
        top = await self.db.fetch(f"""
            SELECT i.reference, count(*) AS count
            {_interactions_sql(True)}
            AND i.type = 'mine'
            GROUP BY i.reference
            ORDER BY count DESC, i.reference
            LIMIT 10
        """, guild_id, start, end, thorny_id)

        ores = await self.db.fetch(f"""
            SELECT i.reference, count(*) AS count
            {_interactions_sql(True)}
            AND i.type = 'mine'
            AND (strpos(i.reference, '_ore') > 0 OR strpos(i.reference, 'ancient_debris') > 0)
            GROUP BY i.reference
            ORDER BY count DESC, i.reference
        """, guild_id, start, end, thorny_id)

        return ([ReferenceCount.model_validate(dict(row)) for row in top],
                [ReferenceCount.model_validate(dict(row)) for row in ores])

    async def fetch_depth(
            self, guild_id: int, start: datetime, end: datetime, thorny_id: int
    ) -> tuple[Optional[int], list[DepthBandOut]]:
        """The lowest Y the player mined at, and how much they mined in each depth band"""
        data = await self.db.fetchrow(f"""
            SELECT min(i.coordinates[2]) AS deepest_y,
                   count(*) FILTER (WHERE i.coordinates[2] >= 64) AS surface,
                   count(*) FILTER (WHERE i.coordinates[2] >= 0 AND i.coordinates[2] < 64) AS underground,
                   count(*) FILTER (WHERE i.coordinates[2] < 0) AS deepslate
            {_interactions_sql(True)}
            AND i.type = 'mine'
            AND i.coordinates[2] IS NOT NULL
        """, guild_id, start, end, thorny_id)

        bands = [
            DepthBandOut(from_y=256, to_y=64, count=data['surface']),
            DepthBandOut(from_y=63, to_y=0, count=data['underground']),
            DepthBandOut(from_y=-1, to_y=-64, count=data['deepslate']),
        ]

        return data['deepest_y'], bands

    async def fetch_palette(self, guild_id: int, start: datetime, end: datetime, thorny_id: int) -> list[ReferenceCount]:
        data = await self.db.fetch(f"""
            SELECT i.reference, count(*) AS count
            {_interactions_sql(True)}
            AND i.type = 'place'
            GROUP BY i.reference
            ORDER BY count DESC, i.reference
            LIMIT 8
        """, guild_id, start, end, thorny_id)

        return [ReferenceCount.model_validate(dict(row)) for row in data]

    async def fetch_main_hand(self, guild_id: int, start: datetime, end: datetime, thorny_id: int) -> list[MainHandItemOut]:
        data = await self.db.fetch(f"""
            WITH held AS (
                SELECT i.mainhand AS item, count(*) AS count
                {_interactions_sql(True)}
                AND i.type IN {ACTION_TYPES}
                AND i.mainhand IS NOT NULL
                GROUP BY i.mainhand
            )
            SELECT item, count, count::float8 / (sum(count) OVER ())::float8 AS share
            FROM held
            ORDER BY count DESC, item
            LIMIT 5
        """, guild_id, start, end, thorny_id)

        return [MainHandItemOut.model_validate(dict(row)) for row in data]

    async def fetch_kills(self, guild_id: int, start: datetime, end: datetime, thorny_id: int) -> list[MobCount]:
        data = await self.db.fetch(f"""
            SELECT i.reference AS mob, count(*) AS count
            {_interactions_sql(True)}
            AND i.type = 'kill'
            GROUP BY i.reference
            ORDER BY count DESC, mob
        """, guild_id, start, end, thorny_id)

        return [MobCount.model_validate(dict(row)) for row in data]

    async def fetch_death_causes(self, guild_id: int, start: datetime, end: datetime, thorny_id: int) -> list[CauseCount]:
        data = await self.db.fetch(f"""
            WITH causes AS (
                SELECT i.reference AS cause, count(*) AS count
                {_interactions_sql(True)}
                AND i.type = 'die'
                GROUP BY i.reference
            )
            -- A cause that is another player's gamertag was a PvP death: add their xuid for the head
            SELECT c.cause, c.count,
                   (SELECT p.xuid FROM users."user" p
                    WHERE p.guild_id = $1 AND p.thorny_id <> $4
                    AND lower(p.gamertag) = lower(c.cause) AND p.xuid IS NOT NULL
                    ORDER BY p.thorny_id DESC LIMIT 1) AS xuid
            FROM causes c
            ORDER BY c.count DESC, c.cause
        """, guild_id, start, end, thorny_id)

        return [CauseCount.model_validate(dict(row)) for row in data]

    async def fetch_worst_day(self, guild_id: int, start: datetime, end: datetime, thorny_id: int) -> Optional[DayCount]:
        data = await self.db.fetchrow(f"""
            SELECT (i."time" AT TIME ZONE 'UTC')::date AS day, count(*) AS count
            {_interactions_sql(True)}
            AND i.type = 'die'
            GROUP BY 1
            ORDER BY count DESC, day
            LIMIT 1
        """, guild_id, start, end, thorny_id)

        return DayCount(date=data['day'], count=data['count']) if data else None

    async def fetch_heatmap(self, guild_id: int, start: datetime, end: datetime, thorny_id: int) -> list[ChunkCount]:
        """The player's top 400 overworld chunks by number of interactions, most first"""
        data = await self.db.fetch(f"""
            SELECT i.coordinates[1]::int >> 4 AS x,
                   i.coordinates[3]::int >> 4 AS z,
                   count(*) AS count
            {_interactions_sql(True)}
            AND i.dimension = {OVERWORLD}
            AND i.coordinates[1] IS NOT NULL
            AND i.coordinates[3] IS NOT NULL
            GROUP BY 1, 2
            ORDER BY count DESC, x, z
            LIMIT 400
        """, guild_id, start, end, thorny_id)

        return [ChunkCount.model_validate(dict(row)) for row in data]

    async def fetch_furthest(self, guild_id: int, start: datetime, end: datetime, thorny_id: int) -> Optional[FurthestOut]:
        """The overworld block the player interacted with furthest from 0, 0"""
        data = await self.db.fetchrow(f"""
            SELECT i.coordinates[1]::int AS x,
                   i.coordinates[3]::int AS z,
                   round(sqrt(power(i.coordinates[1]::float8, 2) + power(i.coordinates[3]::float8, 2)))::int AS distance
            {_interactions_sql(True)}
            AND i.dimension = {OVERWORLD}
            AND i.coordinates[1] IS NOT NULL
            AND i.coordinates[3] IS NOT NULL
            ORDER BY distance DESC
            LIMIT 1
        """, guild_id, start, end, thorny_id)

        return FurthestOut.model_validate(dict(data)) if data else None

    async def fetch_daily_quests(
            self, guild_id: int, start: datetime, end: datetime, thorny_id: int
    ) -> tuple[int, list[date]]:
        """
        How many daily quests the player completed, and the UTC days of those quests.
        A daily quest starts at UTC midnight of its day, so its start date is its day.
        """
        data = await self.db.fetch("""
            SELECT (q.start_time AT TIME ZONE 'UTC')::date AS day
            FROM quests_v3.quest_progress qp
            INNER JOIN quests_v3.quest q ON q.quest_id = qp.quest_id
            WHERE q.guild_id = $1
            AND qp.thorny_id = $4
            AND qp.status = 'completed'
            AND q.quest_type = $5
            AND qp.end_time >= $2::timestamptz
            AND qp.end_time < $3::timestamptz
        """, guild_id, start, end, thorny_id, DAILY_QUEST_TYPE)

        return len(data), sorted({row['day'] for row in data})

    async def fetch_first_quest(
            self, guild_id: int, start: datetime, end: datetime, thorny_id: int
    ) -> Optional[FirstQuestOut]:
        data = await self.db.fetchrow("""
            SELECT q.quest_id, q.title, qp.end_time AS completed_at
            FROM quests_v3.quest_progress qp
            INNER JOIN quests_v3.quest q ON q.quest_id = qp.quest_id
            WHERE q.guild_id = $1
            AND qp.thorny_id = $4
            AND qp.status = 'completed'
            AND qp.end_time >= $2::timestamptz
            AND qp.end_time < $3::timestamptz
            ORDER BY qp.end_time
            LIMIT 1
        """, guild_id, start, end, thorny_id)

        return FirstQuestOut.model_validate(dict(data)) if data else None

    async def fetch_crew(self, guild_id: int, start: datetime, end: datetime, thorny_id: int) -> list[CrewMateOut]:
        """The 5 players who were online at the same time as this player the most"""
        data = await self.db.fetch(f"""
            WITH {_sessions_sql(False)},
            mine AS (
                SELECT s, e FROM sessions WHERE thorny_id = $4 AND e > s
            ),
            overlap AS (
                SELECT o.thorny_id,
                       sum(extract(epoch FROM least(m.e, o.e) - greatest(m.s, o.s)))::bigint AS overlap_seconds
                FROM mine m
                INNER JOIN sessions o ON o.s < m.e AND o.e > m.s
                WHERE o.thorny_id <> $4
                GROUP BY o.thorny_id
            )
            SELECT o.thorny_id, coalesce(u.gamertag, u.whitelist, u.username) AS gamertag, u.xuid, o.overlap_seconds
            FROM overlap o
            INNER JOIN users."user" u ON u.thorny_id = o.thorny_id
            WHERE o.overlap_seconds > 0
            ORDER BY o.overlap_seconds DESC, o.thorny_id
            LIMIT 5
        """, guild_id, start, end, thorny_id)

        return [CrewMateOut.model_validate(dict(row)) for row in data]

    async def fetch_projects(
            self, guild_id: int, start: date, until: date, thorny_id: int
    ) -> tuple[int, int, int, list[str]]:
        """
        Projects the player created in the year, and projects they are a member of (but
        don't own) that were active during the year. Returns joined, created, pins, names.
        """
        data = await self.db.fetch("""
            SELECT p.name,
                   p.owner_id = $4 AS owned,
                   p.pin_id IS NOT NULL AS pinned
            FROM projects.project p
            WHERE p.guild_id = $1
            AND (
                (p.owner_id = $4 AND p.started_on >= $2 AND p.started_on <= $3)
                OR (
                    p.owner_id <> $4
                    AND p.started_on <= $3
                    AND (p.completed_on IS NULL OR p.completed_on >= $2)
                    AND EXISTS (
                        SELECT 1 FROM projects.members m
                        WHERE m.project_id = p.project_id AND m.user_id = $4
                    )
                )
            )
            ORDER BY p.started_on, p.name
        """, guild_id, start, until, thorny_id)

        created = sum(1 for row in data if row['owned'])
        pins = sum(1 for row in data if row['pinned'])

        return len(data) - created, created, pins, [row['name'] for row in data]

    # ---------- Stored Rollbacks ----------

    async def fetch_player_year(self, thorny_id: int, year: int) -> Optional[RollbackPlayerDB]:
        data = await self.db.fetchrow("""
            SELECT * FROM rollback.player_year
            WHERE thorny_id = $1
            AND "year" = $2
        """, thorny_id, year)

        return RollbackPlayerDB.model_validate(dict(data)) if data else None

    async def queue_player_year(
            self, guild_id: int, thorny_id: int, year: int, reset_attempts: bool
    ) -> RollbackPlayerDB:
        """
        Marks the player's Rollback as queued, keeping any data already computed.
        `reset_attempts` forgets earlier failures, e.g. because the cut-off moved.
        """
        data = await self.db.fetchrow("""
            INSERT INTO rollback.player_year (thorny_id, "year", guild_id, status, progress, error)
            VALUES ($1, $2, $3, 'queued', 0, NULL)
            ON CONFLICT (thorny_id, "year") DO UPDATE
            SET status = 'queued',
                progress = 0,
                error = NULL,
                guild_id = excluded.guild_id,
                attempts = CASE WHEN $4 THEN 0 ELSE rollback.player_year.attempts END
            RETURNING *
        """, thorny_id, year, guild_id, reset_attempts)

        return RollbackPlayerDB.model_validate(dict(data))

    async def set_status(
            self, thorny_id: int, year: int, status: RollbackStatus, progress: float, error: Optional[str] = None
    ) -> None:
        await self.db.execute("""
            UPDATE rollback.player_year
            SET status = $3, progress = $4, error = $5
            WHERE thorny_id = $1
            AND "year" = $2
        """, thorny_id, year, status, progress, error)

    async def set_progress(self, thorny_id: int, year: int, progress: float) -> None:
        await self.db.execute("""
            UPDATE rollback.player_year
            SET progress = $3
            WHERE thorny_id = $1
            AND "year" = $2
        """, thorny_id, year, progress)

    async def set_failed(
            self, thorny_id: int, year: int, error: str, data_until: Optional[date], version: int
    ) -> None:
        """
        Marks the Rollback failed for this cut-off and version, and counts the attempt.
        Any earlier data is kept, but a failed Rollback is not served.
        """
        await self.db.execute("""
            UPDATE rollback.player_year
            SET status = 'failed',
                error = $3,
                computed_at = now(),
                data_until = $4,
                version = $5,
                attempts = attempts + 1
            WHERE thorny_id = $1
            AND "year" = $2
        """, thorny_id, year, error, data_until, version)

    async def save_ready(
            self,
            thorny_id: int,
            year: int,
            data: dict,
            title: dict,
            banner: dict,
            hidden: list[str],
            data_until: date,
            version: int,
    ) -> None:
        await self.db.execute("""
            UPDATE rollback.player_year
            SET status = 'ready',
                progress = 1,
                error = NULL,
                data = $3::jsonb,
                title = $4::jsonb,
                banner = $5::jsonb,
                hidden = $6,
                data_until = $7,
                version = $8,
                attempts = 0,
                computed_at = now()
            WHERE thorny_id = $1
            AND "year" = $2
        """, thorny_id, year, json.dumps(data, default=str), json.dumps(title, default=str),
            json.dumps(banner, default=str), hidden, data_until, version)

    async def fetch_unfinished(self) -> list[RollbackPlayerDB]:
        """Rollbacks left queued or computing, e.g. by a restart"""
        data = await self.db.fetch("""
            SELECT * FROM rollback.player_year
            WHERE status IN ('queued', 'computing')
        """)

        return [RollbackPlayerDB.model_validate(dict(row)) for row in data]

    async def fetch_hall(self, guild_id: int, year: int) -> list[tuple[RollbackPlayerDB, Optional[str]]]:
        """
        Rollbacks that their player finished watching, with the player's gamertag. Any status,
        so a player does not drop out while their Rollback is recomputed, as long as it has a banner.
        """
        data = await self.db.fetch("""
            SELECT py.*, coalesce(u.gamertag, u.whitelist, u.username) AS gamertag
            FROM rollback.player_year py
            INNER JOIN rollback.view v ON v.thorny_id = py.thorny_id AND v."year" = py."year"
            INNER JOIN users."user" u ON u.thorny_id = py.thorny_id
            WHERE py.guild_id = $1
            AND py."year" = $2
            AND py.banner IS NOT NULL
            AND py.title IS NOT NULL
            AND v.completed_at IS NOT NULL
            ORDER BY v.completed_at
        """, guild_id, year)

        result = []
        for row in data:
            row = dict(row)
            gamertag = row.pop('gamertag')
            result.append((RollbackPlayerDB.model_validate(row), gamertag))

        return result

    # ---------- Server baseline ----------

    async def fetch_server_year(self, guild_id: int, year: int) -> Optional[RollbackServerDB]:
        data = await self.db.fetchrow("""
            SELECT * FROM rollback.server_year
            WHERE guild_id = $1
            AND "year" = $2
        """, guild_id, year)

        return RollbackServerDB.model_validate(dict(data)) if data else None

    async def save_server_year(
            self, guild_id: int, year: int, data_until: date, version: int, data: ServerYearData
    ) -> RollbackServerDB:
        row = await self.db.fetchrow("""
            INSERT INTO rollback.server_year (guild_id, "year", data_until, version, data, computed_at)
            VALUES ($1, $2, $3, $4, $5::jsonb, now())
            ON CONFLICT (guild_id, "year") DO UPDATE
            SET data_until = excluded.data_until,
                version = excluded.version,
                data = excluded.data,
                computed_at = excluded.computed_at
            RETURNING *
        """, guild_id, year, data_until, version, data.model_dump_json())

        return RollbackServerDB.model_validate(dict(row))

    # ---------- Views ----------

    async def fetch_view(self, thorny_id: int, year: int) -> RollbackViewDB:
        data = await self.db.fetchrow("""
            SELECT * FROM rollback.view
            WHERE thorny_id = $1
            AND "year" = $2
        """, thorny_id, year)

        return RollbackViewDB.model_validate(dict(data)) if data else RollbackViewDB(thorny_id=thorny_id, year=year)

    async def record_view(self, thorny_id: int, year: int, event: ViewEvent) -> RollbackViewDB:
        """Records the first time the player opened, completed or shared their Rollback"""
        column = VIEW_COLUMNS[event]

        data = await self.db.fetchrow(f"""
            INSERT INTO rollback.view (thorny_id, "year", {column})
            VALUES ($1, $2, now())
            ON CONFLICT (thorny_id, "year") DO UPDATE
            SET {column} = coalesce(rollback.view.{column}, excluded.{column})
            RETURNING *
        """, thorny_id, year)

        return RollbackViewDB.model_validate(dict(data))
