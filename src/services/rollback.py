import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from opentelemetry import trace

from src.errors import NotFound
from src.models.rollback import (
    ROLLBACK_VERSION,
    BannerOut,
    BestiaryOut,
    BuildingOut,
    CauseCount,
    ChunkOut,
    CrewOut,
    DeathsOut,
    DimensionsOut,
    FirstLoginOut,
    HallEntryOut,
    MainHandOut,
    MiningOut,
    PlayerMetrics,
    PlaytimeOut,
    ProjectsOut,
    QuestsOut,
    RollbackDataOut,
    RollbackPlayerDB,
    RollbackPlayerOut,
    RollbackServerDB,
    RollbackServerOut,
    RollbackStatusOut,
    RollbackViewOut,
    ServerTotals,
    ServerYearData,
    TerritoryOut,
    TitleCount,
    TitleOut,
    ViewEvent,
)
from src.repositories.guild import GuildRepository
from src.repositories.rollback import RollbackRepository
from src.repositories.user import UserRepository
from src.utils.rollback import (
    TITLES,
    Baseline,
    build_banner,
    build_title,
    choose_title,
    cutoff_for,
    find_nemesis,
    hidden_slides,
    is_stale,
    longest_streak,
    needs_compute,
    rarest_kill,
    title_counts,
    year_window,
)
from src.utils.rollback_queue import RollbackKey, RollbackQueue
from src.utils.tracing import traced

logger = logging.getLogger(__name__)

# A failed baseline is only retried once it has been failed for this long
FAILED_RETRY_AFTER = timedelta(seconds=30)
MAX_ERROR_LENGTH = 500

# One baseline computation per guild and year at a time, shared by every service instance
_baseline_locks: dict[tuple[int, int], asyncio.Lock] = {}
# Baselines being computed in the background for a request, and the last one's error
_baseline_tasks: dict[tuple[int, int], asyncio.Task] = {}
_baseline_failures: dict[tuple[int, int], tuple[datetime, str]] = {}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class RollbackService:
    """
    The yearly Rollback (year in review). Player Rollbacks are computed in the background
    by the workers in `src.tasks.rollback`; requests only read them or queue them.
    """

    def __init__(
            self,
            rollback_repo: RollbackRepository,
            user_repo: UserRepository,
            guild_repo: GuildRepository,
            queue: RollbackQueue,
            data_until: date,
            enabled: bool = True,
    ):
        self.rollback_repo = rollback_repo
        self.user_repo = user_repo
        self.guild_repo = guild_repo
        self.queue = queue
        self.data_until = data_until
        self.enabled = enabled

    def _cutoff(self, year: int) -> date:
        cutoff = cutoff_for(year, self.data_until, _utc_now().date()) if self.enabled else None
        if cutoff is None:
            raise NotFound("Rollback")

        return cutoff

    # ---------- Status and queueing ----------

    def _status_out(self, row: RollbackPlayerDB) -> RollbackStatusOut:
        key = (row.guild_id, row.thorny_id, row.year)

        return RollbackStatusOut(
            status=row.status,
            position=self.queue.position(key) or 0,
            # Stored as a 4-byte real, so round off its float noise
            progress=round(row.progress, 3),
            error=row.error,
        )

    @staticmethod
    def _needs_compute(row: Optional[RollbackPlayerDB], cutoff: date) -> bool:
        if row is None:
            return True

        return needs_compute(row.status, row.data_until, row.version, row.attempts, row.computed_at,
                             cutoff, ROLLBACK_VERSION, _utc_now())

    async def _queue(
            self, guild_id: int, thorny_id: int, year: int, cutoff: date, row: Optional[RollbackPlayerDB]
    ) -> RollbackStatusOut:
        key = (guild_id, thorny_id, year)

        if self._needs_compute(row, cutoff):
            # Failures only count against the same cut-off and version
            fresh_start = row is None or is_stale(row.data_until, row.version, cutoff, ROLLBACK_VERSION)
            row = await self.rollback_repo.queue_player_year(guild_id, thorny_id, year, reset_attempts=fresh_start)
            self.queue.put(key)
        elif row.status in ("queued", "computing") and not self.queue.contains(key):
            # Left behind, e.g. by a restart
            self.queue.put(key)

        return self._status_out(row)

    @traced
    async def request_compute(self, guild_id: int, thorny_id: int, year: int) -> RollbackStatusOut:
        """Queues the player's Rollback if it is missing, stale or failed"""
        span = trace.get_current_span()
        span.set_attribute("guild.id", guild_id)
        span.set_attribute("user.thorny_id", thorny_id)

        cutoff = self._cutoff(year)
        await self.user_repo.fetch(guild_id, thorny_id)

        row = await self.rollback_repo.fetch_player_year(thorny_id, year)
        return await self._queue(guild_id, thorny_id, year, cutoff, row)

    @traced
    async def get_player(self, guild_id: int, thorny_id: int, year: int,
                         queue: bool = True) -> RollbackPlayerOut | RollbackStatusOut:
        """
        The player's Rollback when it is ready and fresh, otherwise its status (and it gets queued).
        With queue=False nothing is queued: the last finished Rollback is returned even if it is
        out of date, and NotFound is raised if there is none. For public pages, so visitors can't
        start computes for other players.
        """
        span = trace.get_current_span()
        span.set_attribute("guild.id", guild_id)
        span.set_attribute("user.thorny_id", thorny_id)

        cutoff = self._cutoff(year)
        user = await self.user_repo.fetch(guild_id, thorny_id)

        row = await self.rollback_repo.fetch_player_year(thorny_id, year)
        if not queue:
            if row is None or row.status != "ready" or row.data is None:
                raise NotFound("Rollback")
        elif row is None or row.status != "ready" or self._needs_compute(row, cutoff):
            return await self._queue(guild_id, thorny_id, year, cutoff, row)

        view = await self.rollback_repo.fetch_view(thorny_id, year)

        return RollbackPlayerOut(
            year=year,
            thorny_id=thorny_id,
            gamertag=user.gamertag,
            whitelist=user.whitelist,
            data_until=row.data_until,
            computed_at=row.computed_at,
            version=row.version,
            view=RollbackViewOut(**view.model_dump()),
            title=TitleOut.model_validate(row.title),
            banner=BannerOut.model_validate(row.banner),
            hidden=row.hidden,
            data=RollbackDataOut.model_validate(row.data),
        )

    async def requeue_unfinished(self) -> int:
        """Puts Rollbacks left queued or computing (e.g. by a restart) back in the queue"""
        rows = await self.rollback_repo.fetch_unfinished()

        for row in rows:
            self.queue.put((row.guild_id, row.thorny_id, row.year))

        return len(rows)

    # ---------- Views ----------

    @traced
    async def record_view(self, guild_id: int, thorny_id: int, year: int, event: ViewEvent) -> RollbackViewOut:
        self._cutoff(year)
        await self.user_repo.fetch(guild_id, thorny_id)

        view = await self.rollback_repo.record_view(thorny_id, year, event)
        return RollbackViewOut(**view.model_dump())

    # ---------- Server ----------

    async def ensure_baseline(self, guild_id: int, year: int, cutoff: date) -> RollbackServerDB:
        """
        The guild's baseline for the year, computed and stored if it is missing or stale.
        Only one computation per guild and year runs at once; others wait for it.
        """
        lock = _baseline_locks.setdefault((guild_id, year), asyncio.Lock())

        async with lock:
            server = await self.rollback_repo.fetch_server_year(guild_id, year)
            if server and not is_stale(server.data_until, server.version, cutoff, ROLLBACK_VERSION):
                return server

            start, end = year_window(year, cutoff)
            baseline = Baseline(await self.rollback_repo.fetch_metrics(guild_id, start, end))

            totals = ServerTotals(
                playtime_seconds=sum(p.playtime for p in baseline.players),
                blocks_mined=sum(p.blocks_mined for p in baseline.players),
                blocks_placed=sum(p.blocks_placed for p in baseline.players),
                kills=sum(p.kills for p in baseline.players),
                deaths=sum(p.deaths for p in baseline.players),
                quests_completed=sum(p.quests_completed for p in baseline.players),
                projects_created=await self.rollback_repo.count_projects_created(guild_id, start.date(), cutoff),
            )

            data = ServerYearData(
                players=baseline.players,
                titles=title_counts(baseline),
                totals=totals,
                mob_killers=await self.rollback_repo.fetch_mob_killers(guild_id, start, end),
                busiest_day=await self.rollback_repo.fetch_busiest_day(guild_id, start, end),
                top_death_cause=await self.rollback_repo.fetch_top_death_cause(guild_id, start, end),
            )

            return await self.rollback_repo.save_server_year(guild_id, year, cutoff, ROLLBACK_VERSION, data)

    async def _warm_baseline(self, guild_id: int, year: int, cutoff: date) -> None:
        key = (guild_id, year)
        try:
            await self.ensure_baseline(guild_id, year, cutoff)
            _baseline_failures.pop(key, None)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.exception("Rollback baseline %s failed", key)
            _baseline_failures[key] = (_utc_now(), f"{type(e).__name__}: {e}"[:MAX_ERROR_LENGTH])

    def _baseline_status(self, guild_id: int, year: int, cutoff: date) -> RollbackStatusOut:
        """
        Starts computing the baseline in the background, unless it already is,
        and says where it is at. A failed baseline is retried after FAILED_RETRY_AFTER.
        """
        key = (guild_id, year)

        failure = _baseline_failures.get(key)
        if failure and _utc_now() - failure[0] < FAILED_RETRY_AFTER:
            return RollbackStatusOut(status="failed", position=0, progress=0, error=failure[1])

        task = _baseline_tasks.get(key)
        if task is None or task.done():
            _baseline_tasks[key] = asyncio.create_task(self._warm_baseline(guild_id, year, cutoff))

        lock = _baseline_locks.get(key)
        computing = lock is not None and lock.locked()
        return RollbackStatusOut(status="computing" if computing else "queued", position=0, progress=0)

    async def warm_baselines(self) -> None:
        """
        Computes the current year's baseline of every active guild that is missing or stale,
        so no request has to wait for one. Run by the workers on startup and periodically,
        which catches the cut-off moving.
        """
        year = self.data_until.year
        cutoff = cutoff_for(year, self.data_until, _utc_now().date()) if self.enabled else None
        if cutoff is None:
            return

        for guild_id in await self.rollback_repo.fetch_guild_ids():
            await self._warm_baseline(guild_id, year, cutoff)

    @traced
    async def get_server(self, guild_id: int, year: int) -> RollbackServerOut | RollbackStatusOut:
        """
        The server's year, or while its baseline is missing or stale, the baseline's status
        (and it is computed in the background).
        """
        span = trace.get_current_span()
        span.set_attribute("guild.id", guild_id)

        cutoff = self._cutoff(year)
        server = await self.rollback_repo.fetch_server_year(guild_id, year)
        if server is None or is_stale(server.data_until, server.version, cutoff, ROLLBACK_VERSION):
            return self._baseline_status(guild_id, year, cutoff)

        order = {t.key: i for i, t in enumerate(TITLES)}
        titles = sorted(
            (TitleCount(key=key, count=count) for key, count in server.data.titles.items() if count > 0),
            key=lambda t: (-t.count, order[t.key]),
        )

        hall = [
            HallEntryOut(
                thorny_id=row.thorny_id,
                gamertag=gamertag,
                title_key=row.title["key"],
                banner=BannerOut.model_validate(row.banner),
            )
            for row, gamertag in await self.rollback_repo.fetch_hall(guild_id, year)
            if row.title and row.banner
        ]

        return RollbackServerOut(
            year=year,
            data_until=server.data_until,
            players=len(server.data.players),
            totals=server.data.totals,
            busiest_day=server.data.busiest_day,
            top_death_cause=server.data.top_death_cause,
            titles=titles,
            hall=hall,
        )

    # ---------- Computing ----------

    async def compute_player(self, key: RollbackKey) -> None:
        """Computes and stores a player's Rollback. Failures are stored on the Rollback, not raised"""
        guild_id, thorny_id, year = key

        try:
            await self._compute_player(guild_id, thorny_id, year)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.exception("Rollback %s failed", key)
            error = f"{type(e).__name__}: {e}"[:MAX_ERROR_LENGTH]
            cutoff = cutoff_for(year, self.data_until, _utc_now().date())
            await self.rollback_repo.set_failed(thorny_id, year, error, cutoff, ROLLBACK_VERSION)

    async def _compute_player(self, guild_id: int, thorny_id: int, year: int) -> None:
        cutoff = self._cutoff(year)
        start, end = year_window(year, cutoff)
        repo = self.rollback_repo
        args = (guild_id, start, end, thorny_id)

        await repo.set_status(thorny_id, year, "computing", 0)

        steps: list[Callable[[], Awaitable]] = []
        results: dict[str, object] = {}

        def step(name: str, call: Callable[[], Awaitable]) -> None:
            async def run():
                results[name] = await call()
            steps.append(run)

        step("server", lambda: self.ensure_baseline(guild_id, year, cutoff))
        step("guild", lambda: self.guild_repo.fetch(guild_id))
        step("metrics", lambda: repo.fetch_metrics(*args))
        step("first_login", lambda: repo.fetch_first_login(*args))
        step("daily", lambda: repo.fetch_daily_seconds(*args))
        step("hourly", lambda: repo.fetch_hourly_seconds(*args))
        step("sessions", lambda: repo.fetch_session_stats(*args))
        step("mined", lambda: repo.fetch_mined(*args))
        step("depth", lambda: repo.fetch_depth(*args))
        step("palette", lambda: repo.fetch_palette(*args))
        step("main_hand", lambda: repo.fetch_main_hand(*args))
        step("kills", lambda: repo.fetch_kills(*args))
        step("causes", lambda: repo.fetch_death_causes(*args))
        step("worst_day", lambda: repo.fetch_worst_day(*args))
        step("heatmap", lambda: repo.fetch_heatmap(*args))
        step("furthest", lambda: repo.fetch_furthest(*args))
        step("dailies", lambda: repo.fetch_daily_quests(*args))
        step("first_quest", lambda: repo.fetch_first_quest(*args))
        step("crew", lambda: repo.fetch_crew(*args))
        step("projects", lambda: repo.fetch_projects(guild_id, start.date(), cutoff, thorny_id))

        for done, run in enumerate(steps, start=1):
            await run()
            # Leave the last bit of progress for saving
            await repo.set_progress(thorny_id, year, round(done / (len(steps) + 1), 3))

        server: RollbackServerDB = results["server"]
        baseline = Baseline(server.data.players)
        metrics_rows: list[PlayerMetrics] = results["metrics"]
        metrics = metrics_rows[0] if metrics_rows else PlayerMetrics(thorny_id=thorny_id)

        data = self._build_data(year, cutoff, metrics, baseline, server.data.mob_killers, results)
        choice = choose_title(metrics, baseline)
        title = build_title(choice, server.data.titles, len(baseline), results["guild"].name)
        banner = build_banner(title, data, thorny_id, year)

        await repo.save_ready(
            thorny_id, year,
            data=data.model_dump(mode="json"),
            title=title.model_dump(mode="json"),
            banner=banner.model_dump(mode="json"),
            hidden=hidden_slides(data),
            data_until=cutoff,
            version=ROLLBACK_VERSION,
        )

    @staticmethod
    def _build_data(
            year: int,
            cutoff: date,
            metrics: PlayerMetrics,
            baseline: Baseline,
            mob_killers: dict[str, int],
            results: dict,
    ) -> RollbackDataOut:
        first_login, first_action = results["first_login"]
        daily: dict[str, int] = results["daily"]
        sessions, longest = results["sessions"]
        top_blocks, ores = results["mined"]
        deepest_y, depth_bands = results["depth"]
        kills = results["kills"]
        causes: list[CauseCount] = results["causes"]
        heatmap = results["heatmap"]
        dailies, daily_days = results["dailies"]
        crew = results["crew"]
        joined, created, pins, names = results["projects"]

        days_in_window = (cutoff - date(year, 1, 1)).days + 1
        total = metrics.total_actions
        nether = metrics.nether_actions / total if total else 0.0
        the_end = metrics.end_actions / total if total else 0.0
        overworld = (total - metrics.nether_actions - metrics.end_actions) / total if total else 0.0

        return RollbackDataOut(
            first_login=FirstLoginOut(time=first_login, first_action=first_action),
            playtime=PlaytimeOut(
                total_seconds=metrics.playtime,
                days_played=len(daily),
                days_missed=max(days_in_window - len(daily), 0),
                sessions=sessions,
                daily_seconds=daily,
                hourly_seconds_utc=results["hourly"],
                night_share=metrics.night_share,
                longest_session=longest,
                average_session_seconds=metrics.playtime // sessions if sessions else 0,
                percentile=baseline.percentile("hearthkeeper", metrics.playtime),
            ),
            mining=MiningOut(
                blocks_mined=metrics.blocks_mined,
                deepest_y=deepest_y,
                percentile=baseline.percentile("deepslate_warden", metrics.blocks_mined),
                top_blocks=top_blocks,
                ores=ores,
                depth_bands=depth_bands,
            ),
            building=BuildingOut(
                blocks_placed=metrics.blocks_placed,
                percentile=baseline.percentile("thornwright", metrics.blocks_placed),
                palette=results["palette"],
            ),
            main_hand=MainHandOut(top=results["main_hand"]),
            bestiary=BestiaryOut(
                kills=metrics.kills,
                percentile=baseline.percentile("bladesong", metrics.kills),
                mobs=kills,
                rarest_kill=rarest_kill(kills, mob_killers),
            ),
            deaths=DeathsOut(
                deaths=metrics.deaths,
                percentile=baseline.percentile("respawner", metrics.deaths),
                causes=causes,
                nemesis=find_nemesis(causes),
                worst_day=results["worst_day"],
            ),
            dimensions=DimensionsOut(overworld=overworld, nether=nether, the_end=the_end),
            territory=TerritoryOut(
                chunks=metrics.chunks,
                percentile=baseline.percentile("cartographer", metrics.chunks),
                home_chunk=ChunkOut(x=heatmap[0].x, z=heatmap[0].z) if heatmap else None,
                furthest=results["furthest"],
                heatmap=heatmap,
            ),
            quests=QuestsOut(
                completed=metrics.quests_completed,
                dailies=dailies,
                longest_daily_streak=longest_streak(daily_days),
                percentile=baseline.percentile("questsworn", metrics.quests_completed),
                first=results["first_quest"],
            ),
            crew=CrewOut(duo=crew[0] if crew else None, crew=crew),
            projects=ProjectsOut(joined=joined, created=created, pins=pins, names=names),
        )
