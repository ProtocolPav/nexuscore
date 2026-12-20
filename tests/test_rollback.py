import asyncio
from datetime import date, datetime, timedelta, timezone

from src.models.rollback import (
    BestiaryOut, BuildingOut, CauseCount, CrewMateOut, CrewOut, DeathsOut, DepthBandOut, DimensionsOut, FirstLoginOut,
    MainHandOut, MiningOut, MobCount, PlayerMetrics, PlaytimeOut, ProjectsOut, QuestsOut, ReferenceCount, RollbackDataOut,
    ROLLBACK_VERSION, RollbackPlayerDB, TerritoryOut,
)
from src.services.rollback import RollbackService
from src.utils.rollback import (
    Baseline, block_color, find_nemesis, normalize_cause, build_banner, build_title, choose_title, cutoff_for, hidden_slides, is_stale,
    longest_streak, percentile, rarest_kill, title_counts, year_window,
)
from src.utils.rollback_queue import RollbackQueue


def metrics(thorny_id: int, **values) -> PlayerMetrics:
    return PlayerMetrics(thorny_id=thorny_id, **values)


def data(**overrides) -> RollbackDataOut:
    base = dict(
        first_login=FirstLoginOut(),
        playtime=PlaytimeOut(total_seconds=0, days_played=0, days_missed=0, sessions=0, daily_seconds={},
                             hourly_seconds_utc=[0] * 24, night_share=0, average_session_seconds=0, percentile=0),
        mining=MiningOut(blocks_mined=0, percentile=0, top_blocks=[], ores=[],
                         depth_bands=[DepthBandOut(from_y=256, to_y=64, count=0)]),
        building=BuildingOut(blocks_placed=0, percentile=0, palette=[]),
        main_hand=MainHandOut(top=[]),
        bestiary=BestiaryOut(kills=0, percentile=0, mobs=[]),
        deaths=DeathsOut(deaths=0, percentile=0, causes=[]),
        dimensions=DimensionsOut(overworld=0, nether=0, the_end=0),
        territory=TerritoryOut(chunks=0, percentile=0, heatmap=[]),
        quests=QuestsOut(completed=0, dailies=0, longest_daily_streak=0, percentile=0),
        crew=CrewOut(crew=[]),
        projects=ProjectsOut(joined=0, created=0, pins=0, names=[]),
    )
    base.update(overrides)
    return RollbackDataOut(**base)


# ---------- Window and staleness ----------

def test_cutoff_is_the_setting_once_it_has_passed():
    assert cutoff_for(2026, date(2026, 12, 26), date(2026, 12, 27)) == date(2026, 12, 26)
    assert cutoff_for(2026, date(2026, 12, 26), date(2027, 3, 1)) == date(2026, 12, 26)


def test_cutoff_is_yesterday_before_the_setting():
    assert cutoff_for(2026, date(2026, 12, 26), date(2026, 12, 19)) == date(2026, 12, 18)


def test_cutoff_missing_for_years_without_data():
    assert cutoff_for(2026, date(2026, 12, 26), date(2026, 1, 1)) is None
    assert cutoff_for(2027, date(2026, 12, 26), date(2026, 12, 27)) is None
    assert cutoff_for(2025, date(2026, 12, 26), date(2026, 12, 27)) is None


def test_year_window_ends_the_day_after_the_cutoff():
    start, end = year_window(2026, date(2026, 12, 26))
    assert start == datetime(2026, 1, 1, tzinfo=timezone.utc)
    assert end == datetime(2026, 12, 27, tzinfo=timezone.utc)


def test_staleness():
    assert is_stale(None, 1, date(2026, 12, 26), 1)
    assert is_stale(date(2026, 12, 25), 1, date(2026, 12, 26), 1)
    assert is_stale(date(2026, 12, 26), 0, date(2026, 12, 26), 1)
    assert not is_stale(date(2026, 12, 26), 1, date(2026, 12, 26), 1)
    assert is_stale(date(2026, 12, 26), 1, date(2026, 12, 20), 1)


def _row(status: str, **values) -> RollbackPlayerDB:
    values.setdefault("data_until", date(2026, 12, 26))
    return RollbackPlayerDB(thorny_id=1, year=2026, guild_id=1, status=status, progress=0, version=ROLLBACK_VERSION, **values)


def test_needs_compute():
    cutoff = date(2026, 12, 26)
    now = datetime.now(timezone.utc)

    assert RollbackService._needs_compute(None, cutoff)
    assert not RollbackService._needs_compute(_row("ready"), cutoff)
    assert RollbackService._needs_compute(_row("ready"), date(2026, 12, 27))
    assert not RollbackService._needs_compute(_row("queued"), cutoff)
    assert not RollbackService._needs_compute(_row("computing"), cutoff)
    assert not RollbackService._needs_compute(_row("failed", attempts=1, computed_at=now), cutoff)
    assert RollbackService._needs_compute(_row("failed", attempts=1, computed_at=now - timedelta(minutes=5)), cutoff)


def test_failed_retries_back_off_then_stop():
    cutoff = date(2026, 12, 26)
    now = datetime.now(timezone.utc)

    def due(attempts: int, ago: timedelta, data_until: date = cutoff) -> bool:
        return RollbackService._needs_compute(
            _row("failed", attempts=attempts, computed_at=now - ago, data_until=data_until), cutoff
        )

    assert not due(1, timedelta(seconds=20))
    assert due(1, timedelta(seconds=31))
    assert not due(2, timedelta(seconds=90))
    assert due(2, timedelta(minutes=3))
    assert not due(3, timedelta(minutes=9))
    assert due(3, timedelta(minutes=11))
    assert not due(4, timedelta(days=3))
    # A new cut-off starts over
    assert due(4, timedelta(seconds=1), data_until=date(2026, 12, 25))


# ---------- Percentiles and titles ----------

def test_percentile_counts_strictly_lower():
    assert percentile(5, [1, 5, 5, 9]) == 0.25
    assert percentile(10, [1, 5, 5, 9]) == 1.0
    assert percentile(1, [1, 5]) == 0.0
    assert percentile(3, []) == 0.0


def test_baseline_skips_players_without_data():
    baseline = Baseline([metrics(1, playtime=10), metrics(2)])
    assert len(baseline) == 1


def test_choose_title_highest_percentile_wins():
    miner = metrics(1, blocks_mined=1000, blocks_placed=10, playtime=100, total_actions=1010)
    others = [metrics(i, blocks_mined=10, blocks_placed=500, playtime=5000, total_actions=510) for i in range(2, 6)]
    baseline = Baseline([miner, *others])

    choice = choose_title(miner, baseline)
    assert choice.key == "deepslate_warden"
    assert choice.value == 1000
    assert choice.percentile == 0.8


def test_choose_title_ties_go_to_the_earlier_title():
    player = metrics(1, blocks_mined=50, blocks_placed=50, total_actions=100)
    baseline = Baseline([player, metrics(2, blocks_mined=1, blocks_placed=1, total_actions=2)])
    assert choose_title(player, baseline).key == "deepslate_warden"


def test_lantern_bearer_needs_ten_hours():
    owl = metrics(1, playtime=3600, night_seconds=3600)
    baseline = Baseline([owl, metrics(2, playtime=7200, night_seconds=0)])
    assert choose_title(owl, baseline).key != "lantern_bearer"

    owl = metrics(1, playtime=40000, night_seconds=40000)
    baseline = Baseline([owl, metrics(2, playtime=80000, night_seconds=0)])
    assert choose_title(owl, baseline).key == "lantern_bearer"


def test_dimension_titles_need_500_actions():
    player = metrics(1, total_actions=100, nether_actions=100)
    baseline = Baseline([player, metrics(2, total_actions=100)])
    assert choose_title(player, baseline).key != "ember_walker"

    player = metrics(1, total_actions=600, end_actions=600)
    baseline = Baseline([player, metrics(2, total_actions=600, blocks_mined=600)])
    assert choose_title(player, baseline).key == "voidtouched"


def test_choose_title_without_data_is_hearthkeeper():
    assert choose_title(metrics(1), Baseline([metrics(2, playtime=10)])).key == "hearthkeeper"


def test_title_counts_and_build_title():
    players = [
        metrics(1, blocks_mined=1000, total_actions=1000),
        metrics(2, blocks_placed=1000, total_actions=1000),
        metrics(3, blocks_mined=10, blocks_placed=1, total_actions=11, kills=200),
    ]
    baseline = Baseline(players)
    counts = title_counts(baseline)
    assert sum(counts.values()) == 3

    choice = choose_title(players[0], baseline)
    title = build_title(choice, counts, len(baseline), "Everthorn")
    assert title.key == "deepslate_warden"
    assert title.name == "Deepslate Warden"
    assert title.metric == "blocks_mined"
    assert title.reason == "Mined 1,000 blocks, more than 66% of Everthorn"
    assert title.players == 3
    assert title.rarity == counts["deepslate_warden"]

    lowest = build_title(choose_title(metrics(9), baseline), counts, len(baseline), "Everthorn")
    assert lowest.reason == "Played for 0 hours"


# ---------- Streaks ----------

def test_longest_streak():
    assert longest_streak([]) == 0
    assert longest_streak([date(2026, 1, 1)]) == 1
    days = [date(2026, 1, 1), date(2026, 1, 2), date(2026, 1, 3), date(2026, 1, 5), date(2026, 1, 6)]
    assert longest_streak(days) == 3
    assert longest_streak(list(reversed(days)) + [date(2026, 1, 2)]) == 3
    assert longest_streak([date(2026, 12, 31), date(2027, 1, 1)]) == 2


# ---------- Bestiary ----------

def test_rarest_kill():
    mobs = [MobCount(mob="minecraft:zombie", count=50), MobCount(mob="minecraft:warden", count=1),
            MobCount(mob="minecraft:wither", count=1)]
    killers = {"minecraft:zombie": 40, "minecraft:warden": 2, "minecraft:wither": 2}

    rarest = rarest_kill(mobs, killers)
    assert (rarest.mob, rarest.players) == ("minecraft:warden", 2)
    assert rarest_kill([], killers) is None
    assert rarest_kill(mobs, {}) is None


# ---------- Deaths ----------

def test_normalize_cause():
    assert normalize_cause("minecraft:zombie") == "zombie"
    assert normalize_cause("entityExplosion") == "entity_explosion"
    assert normalize_cause("fire_tick") == "fire_tick"
    assert normalize_cause("Zombie") == "zombie"


def test_nemesis_is_the_top_mob_cause():
    causes = [CauseCount(cause="fall", count=9), CauseCount(cause="entityExplosion", count=7),
              CauseCount(cause="zombie", count=3), CauseCount(cause="skeleton", count=3),
              CauseCount(cause="minecraft:skeleton", count=1)]

    nemesis = find_nemesis(causes)
    assert (nemesis.cause, nemesis.count) == ("minecraft:skeleton", 4)


def test_nemesis_ties_go_to_the_first_cause():
    causes = [CauseCount(cause="zombie", count=3), CauseCount(cause="creeper", count=3)]
    assert find_nemesis(causes).cause == "minecraft:zombie"


def test_a_player_can_be_the_nemesis():
    causes = [CauseCount(cause="fall", count=30), CauseCount(cause="Jackson LLL", count=10, xuid="2535400000000001"),
              CauseCount(cause="zombie", count=8), CauseCount(cause="jackson lll", count=6, xuid="2535400000000001")]
    nemesis = find_nemesis(causes)
    assert (nemesis.cause, nemesis.count, nemesis.xuid) == ("Jackson LLL", 16, "2535400000000001")


def test_a_player_named_like_a_cause_is_not_blamed():
    causes = [CauseCount(cause="Fall", count=9, xuid="2535400000000002"), CauseCount(cause="zombie", count=2)]
    assert find_nemesis(causes).cause == "minecraft:zombie"


def test_no_nemesis_without_mob_deaths():
    assert find_nemesis([CauseCount(cause="fall", count=2), CauseCount(cause="lava", count=1)]) is None
    assert find_nemesis([]) is None


# ---------- Banner ----------

def test_block_color():
    assert block_color("minecraft:light_blue_wool") == "light_blue"
    assert block_color("minecraft:blue_wool") == "blue"
    assert block_color("minecraft:deepslate_diamond_ore") == "light_blue"
    assert block_color("minecraft:redstone_ore") == "red"
    assert block_color("minecraft:weathered_copper") == "orange"
    assert block_color("minecraft:stone_bricks") == "gray"
    assert block_color("minecraft:oak_planks") == "brown"
    assert block_color("minecraft:dark_oak_log") == "brown"
    assert block_color("minecraft:something_new") == "light_gray"
    assert block_color(None) == "light_gray"


def test_banner_layers_in_order():
    hourly = [0] * 24
    hourly[22] = 3600
    banner = build_banner("deepslate_warden", data(
        mining=MiningOut(blocks_mined=100, percentile=0, top_blocks=[ReferenceCount(reference="minecraft:stone", count=90)],
                         ores=[ReferenceCount(reference="minecraft:diamond_ore", count=10)], depth_bands=[]),
        building=BuildingOut(blocks_placed=5, percentile=0, palette=[]),
        playtime=PlaytimeOut(total_seconds=3600, days_played=1, days_missed=0, sessions=1, daily_seconds={},
                             hourly_seconds_utc=hourly, night_share=1, average_session_seconds=3600, percentile=0),
        dimensions=DimensionsOut(overworld=0.2, nether=0.8, the_end=0),
        quests=QuestsOut(completed=0, dailies=7, longest_daily_streak=7, percentile=0),
    ))

    assert banner.base == "gray"
    assert [layer.slot for layer in banner.layers] == ["field", "bend", "chief", "bordure", "charge"]
    field, bend, chief, bordure, charge = banner.layers
    assert (field.pattern, field.color) == ("gradient_up", "red")
    assert (bend.pattern, bend.color) == ("diagonal_left", "light_blue")
    assert (chief.pattern, chief.color) == ("stripe_top", "black")
    assert (bordure.pattern, bordure.color) == ("curly_border", "white")
    assert (charge.pattern, charge.color) == ("rhombus", "white")


def test_banner_for_a_builder_in_the_morning():
    hourly = [0] * 24
    hourly[9] = 3600
    banner = build_banner("thornwright", data(
        building=BuildingOut(blocks_placed=50, percentile=0,
                             palette=[ReferenceCount(reference="minecraft:cherry_planks", count=50)]),
        playtime=PlaytimeOut(total_seconds=3600, days_played=1, days_missed=0, sessions=1, daily_seconds={},
                             hourly_seconds_utc=hourly, night_share=0, average_session_seconds=3600, percentile=0),
        dimensions=DimensionsOut(overworld=1, nether=0, the_end=0),
    ))

    field, bend, chief, bordure, charge = banner.layers
    assert banner.base == "green"
    assert (field.pattern, field.color) == ("gradient_up", "green")
    assert (bend.pattern, bend.color) == ("diagonal_right", "pink")
    assert chief.color == "yellow"
    assert bordure.pattern == "border"
    assert charge.pattern == "flower"


def test_banner_with_no_data():
    banner = build_banner("hearthkeeper", data())
    field, bend, chief, bordure, charge = banner.layers
    assert field.color == "green"
    assert (bend.pattern, bend.color) == ("diagonal_right", "light_gray")
    assert chief.color == "orange"
    assert charge.pattern == "bricks"


# ---------- Hidden slides ----------

def test_hidden_slides_with_no_data():
    assert hidden_slides(data()) == ["bestiary", "dimensions", "crew", "quests", "projects"]


def test_hidden_slides_with_data():
    mates = [CrewMateOut(thorny_id=i, overlap_seconds=100) for i in (2, 3)]
    full = data(
        bestiary=BestiaryOut(kills=1, percentile=0, mobs=[]),
        dimensions=DimensionsOut(overworld=0.9, nether=0, the_end=0.1),
        crew=CrewOut(duo=mates[0], crew=mates),
        quests=QuestsOut(completed=0, dailies=1, longest_daily_streak=1, percentile=0),
        projects=ProjectsOut(joined=1, created=0, pins=0, names=["Spawn"]),
    )
    assert hidden_slides(full) == []

    one_mate = data(crew=CrewOut(duo=mates[0], crew=mates[:1]))
    assert "crew" in hidden_slides(one_mate)


# ---------- Queue ----------

def test_queue_dedupes_and_reports_position():
    async def run():
        queue = RollbackQueue()
        a, b = (1, 1, 2026), (1, 2, 2026)

        assert queue.put(a)
        assert not queue.put(a)
        assert queue.put(b)
        assert queue.position(a) == 1
        assert queue.position(b) == 2

        assert await queue.get() == a
        assert queue.position(a) == 0
        assert queue.position(b) == 1
        assert not queue.put(a)

        queue.done(a)
        assert queue.position(a) is None
        assert queue.put(a)
        assert queue.position(a) == 2

    asyncio.run(run())


# ---------- Public reads ----------

class _FakeUsers:
    async def fetch(self, guild_id, thorny_id):
        class User:
            gamertag = "Steve"
            whitelist = "Steve"
        return User()


class _FakeRollbacks:
    def __init__(self, row):
        self.row = row

    async def fetch_player_year(self, thorny_id, year):
        return self.row


class _NoQueue:
    def __getattr__(self, name):
        raise AssertionError(f"queue.{name} must not be used for a public read")


def test_public_read_never_queues_a_missing_rollback():
    from src.errors import NotFound

    service = RollbackService(_FakeRollbacks(None), _FakeUsers(), None, _NoQueue(), date(2026, 12, 26))
    try:
        asyncio.run(service.get_player(1, 7, 2026, queue=False))
    except NotFound:
        return
    raise AssertionError("expected NotFound")
