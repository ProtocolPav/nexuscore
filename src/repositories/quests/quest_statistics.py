from datetime import datetime
from typing import Optional

from src.dependencies.database import Database
from src.errors import NotFound


class QuestStatisticsRepository:
    def __init__(self, db: Database):
        self.db = db

    async def fetch_quest_summary(self, quest_id: int, guild_id: int) -> dict:
        """
        Returns top-level funnel counts, timing stats, and player counts for a quest.
        guild_id is used to scope the quest ownership check.
        Raises NotFound if the quest does not exist within the guild.
        """
        data = await self.db.fetchrow("""
            SELECT
                q.quest_id,
                q.title,
                q.quest_type,

                COUNT(qp.progress_id)                                           AS total_accepts,
                -- Started: the player has begun at least one objective.
                -- Pending/playing split the attempts that are still active by that.
                COUNT(qp.progress_id) FILTER (WHERE qp.status = 'active'
                                                 AND NOT qs.started)            AS total_pending,
                COUNT(qp.progress_id) FILTER (WHERE qp.status = 'active'
                                                 AND qs.started)                AS total_playing,
                COUNT(qp.progress_id) FILTER (WHERE qs.started)                 AS total_started,
                COUNT(qp.progress_id) FILTER (WHERE qp.status = 'completed')    AS total_completed,
                COUNT(qp.progress_id) FILTER (WHERE qp.status = 'failed')       AS total_failed,
                COUNT(qp.progress_id) FILTER (WHERE qp.status = 'abandoned')    AS total_abandoned,

                -- Timing (seconds): only for completed rows that have both start and end.
                -- A quest starts when its first objective does.
                AVG(
                    EXTRACT(EPOCH FROM (qp.end_time - qs.start_time))
                ) FILTER (WHERE qp.status = 'completed'
                            AND qs.start_time IS NOT NULL
                            AND qp.end_time   IS NOT NULL)                      AS avg_completion_time_seconds,

                PERCENTILE_CONT(0.5) WITHIN GROUP (
                    ORDER BY EXTRACT(EPOCH FROM (qp.end_time - qs.start_time))
                ) FILTER (WHERE qp.status = 'completed'
                            AND qs.start_time IS NOT NULL
                            AND qp.end_time   IS NOT NULL)                      AS median_completion_time_seconds,

                MIN(
                    EXTRACT(EPOCH FROM (qp.end_time - qs.start_time))
                ) FILTER (WHERE qp.status = 'completed'
                            AND qs.start_time IS NOT NULL
                            AND qp.end_time   IS NOT NULL)                      AS fastest_completion_seconds,

                MAX(
                    EXTRACT(EPOCH FROM (qp.end_time - qs.start_time))
                ) FILTER (WHERE qp.status = 'completed'
                            AND qs.start_time IS NOT NULL
                            AND qp.end_time   IS NOT NULL)                      AS slowest_completion_seconds,

                COUNT(DISTINCT qp.thorny_id)                                    AS unique_players,

                COUNT(DISTINCT qp.thorny_id) FILTER (WHERE sub.attempt_count > 1) AS repeat_attempt_players

            FROM quests_v3.quest q
            LEFT JOIN quests_v3.quest_progress qp ON qp.quest_id = q.quest_id
            LEFT JOIN LATERAL (
                SELECT
                    MIN(op.start_time)                          AS start_time,
                    COALESCE(BOOL_OR(op.status <> 'pending'), false) AS started
                FROM quests_v3.objective_progress op
                WHERE op.progress_id = qp.progress_id
            ) qs ON true
            LEFT JOIN (
                SELECT thorny_id, COUNT(*) AS attempt_count
                FROM quests_v3.quest_progress
                WHERE quest_id = $1
                GROUP BY thorny_id
            ) sub ON sub.thorny_id = qp.thorny_id
            WHERE q.quest_id = $1
              AND q.guild_id = $2
            GROUP BY q.quest_id, q.title, q.quest_type
        """, quest_id, guild_id)

        if not data:
            raise NotFound("Quest")

        return dict(data)

    async def fetch_objective_statistics(self, quest_id: int) -> list[dict]:
        """
        Returns per-objective funnel and timing stats, sorted by order_index.
        Raises NotFound if no objectives exist for the quest.
        """
        rows = await self.db.fetch("""
            SELECT
                o.objective_id,
                o.order_index,
                o.description,

                -- Pending objectives were never reached by the player
                COUNT(op.progress_id) FILTER (WHERE op.status <> 'pending')         AS players_reached,
                COUNT(op.progress_id) FILTER (WHERE op.status = 'completed')        AS players_completed,
                COUNT(op.progress_id) FILTER (WHERE op.status = 'failed')           AS players_failed,
                COUNT(op.progress_id) FILTER (WHERE op.status = 'abandoned')        AS players_abandoned,

                AVG(
                    EXTRACT(EPOCH FROM (op.end_time - op.start_time))
                ) FILTER (WHERE op.status = 'completed'
                            AND op.start_time IS NOT NULL
                            AND op.end_time   IS NOT NULL)                          AS avg_time_seconds,

                PERCENTILE_CONT(0.5) WITHIN GROUP (
                    ORDER BY EXTRACT(EPOCH FROM (op.end_time - op.start_time))
                ) FILTER (WHERE op.status = 'completed'
                            AND op.start_time IS NOT NULL
                            AND op.end_time   IS NOT NULL)                          AS median_time_seconds

            FROM quests_v3.objective o
            LEFT JOIN quests_v3.objective_progress op ON op.objective_id = o.objective_id
            WHERE o.quest_id = $1
            GROUP BY o.objective_id, o.order_index, o.description
            ORDER BY o.order_index ASC
        """, quest_id)

        if not rows:
            raise NotFound("Quest Objectives")

        return [dict(r) for r in rows]

    async def fetch_completion_times(self, quest_id: int) -> list[float]:
        """
        Returns raw completion durations in seconds for histogram bucketing.
        Returns an empty list if no completions exist yet — not an error condition.
        """
        rows = await self.db.fetch("""
            SELECT EXTRACT(EPOCH FROM (qp.end_time - qs.start_time)) AS duration_seconds
            FROM quests_v3.quest_progress qp
            -- A quest starts when its first objective does
            CROSS JOIN LATERAL (
                SELECT MIN(op.start_time) AS start_time
                FROM quests_v3.objective_progress op
                WHERE op.progress_id = qp.progress_id
            ) qs
            WHERE qp.quest_id = $1
              AND qp.status = 'completed'
              AND qs.start_time IS NOT NULL
              AND qp.end_time   IS NOT NULL
        """, quest_id)

        return [float(r['duration_seconds']) for r in rows]

    async def fetch_daily_activity(self, quest_id: int) -> list[dict]:
        """
        Returns daily accept/completion/failure/abandonment counts for time-series charts.
        Returns an empty list if no activity exists yet — not an error condition.
        """
        rows = await self.db.fetch("""
            SELECT
                accept_time::date                                                       AS date,
                COUNT(*)                                                                AS accepts,
                COUNT(*) FILTER (WHERE status = 'completed')                           AS completions,
                COUNT(*) FILTER (WHERE status = 'failed')                              AS failures,
                COUNT(*) FILTER (WHERE status = 'abandoned')                           AS abandonments
            FROM quests_v3.quest_progress
            WHERE quest_id = $1
            GROUP BY accept_time::date
            ORDER BY accept_time::date ASC
        """, quest_id)

        return [dict(r) for r in rows]

    async def fetch_reward_usage(
            self,
            guild_id: int,
            now: datetime,
            window_start: datetime,
            baseline_start: datetime,
            weeks: int,
            items: Optional[list[str]],
            quest_types: Optional[list[str]],
    ) -> list[dict]:
        """
        Returns one row per reward item (item is NULL for balance) with all-time, recent-window
        and baseline-window amounts. A reward counts as given when its objective progress is
        `completed`, dated by the objective's end_time.
        `weekly` is a JSON array of {weeks_ago, amount} for the last `weeks` rolling 7-day buckets.
        """
        return [dict(r) for r in await self.db.fetch("""
            WITH given AS (
                SELECT
                    r.item,
                    COALESCE(r.count, r.balance, 0)  AS amount,
                    op.end_time,
                    qp.thorny_id
                FROM quests_v3.reward r
                JOIN quests_v3.quest q
                    ON q.quest_id = r.quest_id
                JOIN quests_v3.objective_progress op
                    ON op.objective_id = r.objective_id
                   AND op.status = 'completed'
                JOIN quests_v3.quest_progress qp
                    ON qp.progress_id = op.progress_id
                WHERE q.guild_id = $1
                  AND ($6::varchar[] IS NULL OR r.item = ANY($6::varchar[]))
                  AND ($7::varchar[] IS NULL OR q.quest_type = ANY($7::varchar[]))
            ),
            weekly AS (
                SELECT
                    item,
                    FLOOR(EXTRACT(EPOCH FROM ($2 - end_time)) / 604800)::int  AS weeks_ago,
                    SUM(amount)::int                                          AS amount
                FROM given
                WHERE end_time IS NOT NULL
                  AND end_time <= $2
                  AND end_time > $2 - make_interval(weeks => $5)
                GROUP BY item, weeks_ago
            )
            SELECT
                g.item,
                SUM(g.amount)::int                                                      AS total_amount,
                COUNT(*)::int                                                           AS total_grants,
                COALESCE(SUM(g.amount) FILTER (WHERE g.end_time >= $3), 0)::int         AS recent_amount,
                COUNT(*) FILTER (WHERE g.end_time >= $3)::int                           AS recent_grants,
                COUNT(DISTINCT g.thorny_id) FILTER (WHERE g.end_time >= $3)::int        AS recent_players,
                COALESCE(SUM(g.amount) FILTER (WHERE g.end_time >= $4
                                                 AND g.end_time < $3), 0)::int          AS baseline_total,
                MAX(g.end_time)                                                         AS last_given_at,
                COALESCE((
                    SELECT json_agg(json_build_object('weeks_ago', w.weeks_ago, 'amount', w.amount))
                    FROM weekly w
                    WHERE w.item IS NOT DISTINCT FROM g.item
                ), '[]'::json)::text                                                    AS weekly
            FROM given g
            GROUP BY g.item
            ORDER BY recent_amount DESC, total_amount DESC
        """, guild_id, now, window_start, baseline_start, weeks, items, quest_types)]

    async def fetch_balance_distribution(self, guild_id: int, since: datetime) -> dict:
        """
        Median, 90th percentile and max of Nugs rewards per objective, for quests that started since `since`.
        """
        data = await self.db.fetchrow("""
            SELECT
                PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY r.balance)  AS objective_median,
                PERCENTILE_CONT(0.9) WITHIN GROUP (ORDER BY r.balance)  AS objective_p90,
                MAX(r.balance)                                          AS objective_max,
                COUNT(*)::int                                           AS objectives
            FROM quests_v3.reward r
            JOIN quests_v3.quest q ON q.quest_id = r.quest_id
            WHERE q.guild_id = $1
              AND q.start_time >= $2
              AND r.balance IS NOT NULL
        """, guild_id, since)

        return dict(data)

    async def fetch_quest_balance_by_type(self, guild_id: int, since: datetime) -> list[dict]:
        """
        Median total Nugs paid per quest, grouped by quest type, for quests that started since `since`.
        Only quests with at least one Nugs reward are counted.
        """
        return [dict(r) for r in await self.db.fetch("""
            SELECT
                t.quest_type,
                PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY t.total)  AS median_total,
                COUNT(*)::int                                         AS quests
            FROM (
                SELECT q.quest_id, q.quest_type, SUM(r.balance) AS total
                FROM quests_v3.reward r
                JOIN quests_v3.quest q ON q.quest_id = r.quest_id
                WHERE q.guild_id = $1
                  AND q.start_time >= $2
                  AND r.balance IS NOT NULL
                GROUP BY q.quest_id, q.quest_type
            ) t
            GROUP BY t.quest_type
            ORDER BY t.quest_type
        """, guild_id, since)]
