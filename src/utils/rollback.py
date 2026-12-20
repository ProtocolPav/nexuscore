"""
The pure parts of the Rollback (year in review): the year window, staleness, percentiles,
titles, banners and hidden slides. Nothing here touches the database.
"""
import math
import re
from bisect import bisect_left
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Optional

from src.models.rollback import (
    BannerLayerOut,
    BannerOut,
    CauseCount,
    DimensionsOut,
    MobCount,
    DyeColor,
    PlayerMetrics,
    RarestKillOut,
    RollbackDataOut,
    TitleKey,
    TitleOut,
)

# Rollbacks can't go back further than this
FIRST_YEAR = 2026

# Players need this much playtime for the night-owl title, and this many actions for the dimension titles
NIGHT_TITLE_MIN_SECONDS = 10 * 60 * 60
DIMENSION_TITLE_MIN_ACTIONS = 500

STREAK_BORDER_DAYS = 7
CREW_MIN_MATES = 2


# ---------- Window and staleness ----------

def cutoff_for(year: int, data_until: date, today: date) -> Optional[date]:
    """
    The last UTC day (inclusive) of data in a year's Rollback: the `data_until` setting,
    but never past the end of the year, nor past yesterday, since today is not over yet.
    None when the year has no complete day of data yet.
    """
    cutoff = min(data_until, date(year, 12, 31), today - timedelta(days=1))

    if year < FIRST_YEAR or cutoff < date(year, 1, 1):
        return None

    return cutoff


def year_window(year: int, cutoff: date) -> tuple[datetime, datetime]:
    """[year start, cut-off + 1 day) in UTC"""
    start = datetime(year, 1, 1, tzinfo=timezone.utc)
    end = datetime.combine(cutoff + timedelta(days=1), time.min, tzinfo=timezone.utc)
    return start, end


def is_stale(data_until: Optional[date], version: int, cutoff: date, current_version: int) -> bool:
    # Any move of the cut-off counts, also an earlier one (e.g. ROLLBACK_DATA_UNTIL was lowered)
    return data_until != cutoff or version < current_version


# Wait this long before retrying after the 1st, 2nd and 3rd failure in a row. After that a
# Rollback is not retried until the cut-off or version changes
RETRY_DELAYS = [timedelta(seconds=30), timedelta(minutes=2), timedelta(minutes=10)]


def retry_delay(attempts: int) -> Optional[timedelta]:
    """How long to wait after `attempts` failures in a row, None to stop retrying"""
    if attempts <= 0:
        return timedelta(0)

    return RETRY_DELAYS[attempts - 1] if attempts <= len(RETRY_DELAYS) else None


def needs_compute(
        status: Optional[str],
        data_until: Optional[date],
        version: int,
        attempts: int,
        computed_at: Optional[datetime],
        cutoff: date,
        current_version: int,
        now: datetime,
) -> bool:
    """
    Whether a stored Rollback (status None when there is none) should be queued: it is
    missing, stale, or failed and due a retry. Failures for an older cut-off or version are
    always retried.
    """
    if status is None:
        return True

    if status in ("queued", "computing"):
        return False

    if is_stale(data_until, version, cutoff, current_version):
        return True

    if status == "failed":
        delay = retry_delay(attempts)
        return delay is not None and (computed_at is None or now - computed_at >= delay)

    return False


# ---------- Percentiles and titles ----------

def percentile(value: float, sorted_values: list[float]) -> float:
    """Share of `sorted_values` strictly lower than `value`"""
    if not sorted_values:
        return 0.0

    return bisect_left(sorted_values, value) / len(sorted_values)


@dataclass(frozen=True)
class TitleDefinition:
    key: TitleKey
    name: str
    metric: str
    value: Callable[[PlayerMetrics], float]
    eligible: Callable[[PlayerMetrics], bool]
    reason: Callable[[float], str]


def _always(_: PlayerMetrics) -> bool:
    return True


def _share(value: float) -> int:
    return round(value * 100)


# Ties go to the earlier title
TITLES: list[TitleDefinition] = [
    TitleDefinition("deepslate_warden", "Deepslate Warden", "blocks_mined",
                    lambda m: m.blocks_mined, _always, lambda v: f"Mined {int(v):,} blocks"),
    TitleDefinition("thornwright", "Thornwright", "blocks_placed",
                    lambda m: m.blocks_placed, _always, lambda v: f"Placed {int(v):,} blocks"),
    TitleDefinition("lantern_bearer", "Lantern-Bearer", "night_share",
                    lambda m: m.night_share, lambda m: m.playtime >= NIGHT_TITLE_MIN_SECONDS,
                    lambda v: f"Spent {_share(v)}% of your playtime under the moon"),
    TitleDefinition("cartographer", "Cartographer", "chunks",
                    lambda m: m.chunks, _always, lambda v: f"Explored {int(v):,} chunks"),
    TitleDefinition("ember_walker", "Ember-Walker", "nether_share",
                    lambda m: m.nether_share, lambda m: m.total_actions >= DIMENSION_TITLE_MIN_ACTIONS,
                    lambda v: f"Did {_share(v)}% of everything in the Nether"),
    TitleDefinition("voidtouched", "Voidtouched", "end_share",
                    lambda m: m.end_share, lambda m: m.total_actions >= DIMENSION_TITLE_MIN_ACTIONS,
                    lambda v: f"Did {_share(v)}% of everything in the End"),
    TitleDefinition("questsworn", "Questsworn", "quests_completed",
                    lambda m: m.quests_completed, _always, lambda v: f"Completed {int(v):,} quests"),
    TitleDefinition("hearthkeeper", "Hearthkeeper", "playtime",
                    lambda m: m.playtime, _always, lambda v: f"Played for {int(v) // 3600:,} hours"),
    TitleDefinition("bladesong", "Bladesong", "kills",
                    lambda m: m.kills, _always, lambda v: f"Slew {int(v):,} mobs"),
    TitleDefinition("respawner", "Respawner", "deaths",
                    lambda m: m.deaths, _always, lambda v: f"Died {int(v):,} times"),
]

TITLES_BY_KEY: dict[str, TitleDefinition] = {t.key: t for t in TITLES}
FALLBACK_TITLE: TitleKey = "hearthkeeper"


class Baseline:
    """A guild's player metrics, sorted per title metric for percentile lookups"""

    def __init__(self, players: list[PlayerMetrics]):
        self.players = [p for p in players if p.has_data()]
        self._sorted: dict[str, list[float]] = {
            t.key: sorted(t.value(p) for p in self.players) for t in TITLES
        }

    def __len__(self) -> int:
        return len(self.players)

    def percentile(self, key: TitleKey, value: float) -> float:
        return percentile(value, self._sorted[key])


@dataclass(frozen=True)
class TitleChoice:
    key: TitleKey
    value: float
    percentile: float


def choose_title(metrics: PlayerMetrics, baseline: Baseline) -> TitleChoice:
    """
    The title whose metric the player ranks highest on. A player must have some of the
    metric and meet the title's minimums; with nothing at all, they get Hearthkeeper.
    """
    best: Optional[TitleChoice] = None

    for title in TITLES:
        value = title.value(metrics)
        if value <= 0 or not title.eligible(metrics):
            continue

        choice = TitleChoice(title.key, value, baseline.percentile(title.key, value))
        if best is None or choice.percentile > best.percentile:
            best = choice

    if best is None:
        value = metrics.playtime
        return TitleChoice(FALLBACK_TITLE, value, baseline.percentile(FALLBACK_TITLE, value))

    return best


def title_counts(baseline: Baseline) -> dict[str, int]:
    """How many players in the baseline win each title"""
    counts = {t.key: 0 for t in TITLES}
    for player in baseline.players:
        counts[choose_title(player, baseline).key] += 1

    return counts


def build_title(choice: TitleChoice, counts: dict[str, int], players: int, guild_name: str) -> TitleOut:
    title = TITLES_BY_KEY[choice.key]
    value = choice.value if isinstance(choice.value, float) else int(choice.value)

    reason = title.reason(choice.value)
    # "More than" must hold, so round down. The epsilon keeps e.g. 0.29 * 100 from flooring to 28
    share = math.floor(choice.percentile * 100 + 1e-9)
    if share > 0:
        reason += f", more than {share}% of {guild_name}"

    return TitleOut(
        key=title.key,
        name=title.name,
        reason=reason,
        metric=title.metric,
        value=value,
        percentile=choice.percentile,
        rarity=counts.get(title.key, 0),
        players=players,
    )


# ---------- Streaks ----------

def longest_streak(days: list[date]) -> int:
    """The most consecutive days in `days`"""
    best = current = 0
    previous: Optional[date] = None

    for day in sorted(set(days)):
        current = current + 1 if previous is not None and day - previous == timedelta(days=1) else 1
        best = max(best, current)
        previous = day

    return best


# ---------- Bestiary ----------

def rarest_kill(mobs: list[MobCount], mob_killers: dict[str, int]) -> Optional[RarestKillOut]:
    """Of the mobs the player killed, the one the fewest players on the server killed"""
    known = [m.mob for m in mobs if mob_killers.get(m.mob)]
    if not known:
        return None

    mob = min(known, key=lambda m: (mob_killers[m], m))
    return RarestKillOut(mob=mob, players=mob_killers[mob])


# ---------- Deaths ----------

# Death causes that are not a mob, after `normalize_cause`
NON_MOB_CAUSES = frozenset({
    "anvil", "block_explosion", "campfire", "charging", "contact", "drowning", "entity_attack",
    "entity_explosion", "fall", "falling_block", "fire", "fire_tick", "fireworks", "fly_into_wall",
    "freezing", "lava", "lightning", "mace_smash", "magic", "magma", "none", "override", "piston",
    "projectile", "ram_attack", "self_destruct", "sonic_boom", "soul_campfire", "stalactite",
    "stalagmite", "starve", "suffocation", "suicide", "temperature", "thorns", "void", "wither",
    "suffocate", "drown", "burn", "explosion", "generic",
})


def normalize_cause(cause: str) -> str:
    """`minecraft:entityExplosion` -> `entity_explosion`"""
    name = cause.strip().removeprefix("minecraft:")
    name = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name)
    return name.replace(" ", "_").lower()


def find_nemesis(causes: list[CauseCount]) -> Optional[CauseCount]:
    """
    The mob or player that killed the player most. Mobs come back as `minecraft:<mob>`,
    players as their gamertag with their xuid. Death causes are mostly bare (`fire`,
    `zombie`), so any cause that is not a known non-mob cause and not a player is a mob.
    """
    # Keyed by mob or by xuid, kept in first-seen order. A player keeps the spelling of their
    # most common cause, as `causes` is sorted
    killers: dict[str, CauseCount] = {}
    for cause in causes:
        name = normalize_cause(cause.cause)
        # A player named like a death cause ("Fall") doesn't get the blame for falls
        if not name or name in NON_MOB_CAUSES:
            continue
        if cause.xuid:
            key, label = f"xuid:{cause.xuid}", cause.cause
        else:
            key = label = f"minecraft:{name}"

        seen = killers.get(key)
        killers[key] = CauseCount(cause=seen.cause if seen else label, count=(seen.count if seen else 0) + cause.count,
                                  xuid=cause.xuid)

    if not killers:
        return None

    # Ties go to the killer that comes first, as `causes` is sorted
    return max(killers.values(), key=lambda killer: killer.count)


# ---------- Banner ----------

DYE_COLORS: list[DyeColor] = [
    # Two-word dyes first, so `light_blue` is not read as `blue`
    "light_blue", "light_gray",
    "white", "orange", "magenta", "yellow", "lime", "pink", "gray",
    "cyan", "purple", "blue", "brown", "green", "red", "black",
]

# Matched against whole `_`-separated words of a block ID, first match wins
BLOCK_FAMILIES: list[tuple[str, DyeColor]] = [
    # Ores and their blocks
    ("ancient_debris", "brown"), ("netherite", "brown"),
    ("diamond", "light_blue"), ("emerald", "lime"), ("gold", "yellow"), ("iron", "light_gray"),
    ("copper", "orange"), ("coal", "black"), ("redstone", "red"), ("lapis", "blue"),
    ("quartz", "white"), ("amethyst", "purple"),
    # Wood
    ("cherry", "pink"), ("crimson", "red"), ("warped", "cyan"), ("birch", "white"),
    ("dark_oak", "brown"), ("pale_oak", "white"), ("oak", "brown"), ("spruce", "brown"),
    ("jungle", "brown"), ("acacia", "orange"), ("mangrove", "red"), ("bamboo", "yellow"),
    # Stone and earth
    ("prismarine", "cyan"), ("purpur", "magenta"), ("end_stone", "yellow"), ("sandstone", "yellow"),
    ("sand", "yellow"), ("terracotta", "orange"), ("nether", "red"), ("netherrack", "red"),
    ("blackstone", "black"), ("basalt", "black"), ("obsidian", "black"), ("deepslate", "gray"),
    ("cobblestone", "gray"), ("stone", "gray"), ("andesite", "gray"), ("tuff", "gray"),
    ("gravel", "gray"), ("diorite", "white"), ("calcite", "white"), ("snow", "white"),
    ("granite", "brown"), ("dirt", "brown"), ("mud", "brown"), ("podzol", "brown"),
    ("clay", "light_gray"), ("bricks", "red"), ("brick", "red"),
    # Plants, glass and ice
    ("leaves", "green"), ("grass", "green"), ("moss", "green"), ("vine", "green"), ("cactus", "green"),
    ("glass", "light_blue"), ("ice", "light_blue"),
]

FALLBACK_COLOR: DyeColor = "light_gray"

TITLE_BASE_COLORS: dict[str, DyeColor] = {
    "deepslate_warden": "gray",
    "thornwright": "green",
    "lantern_bearer": "yellow",
    "cartographer": "light_blue",
    "ember_walker": "red",
    "voidtouched": "purple",
    "questsworn": "orange",
    "hearthkeeper": "brown",
    "bladesong": "light_gray",
    "respawner": "black",
}

TITLE_CHARGES: dict[str, str] = {
    "deepslate_warden": "rhombus",
    "thornwright": "flower",
    "lantern_bearer": "circle",
    "cartographer": "globe",
    "ember_walker": "piglin",
    "voidtouched": "flow",
    "questsworn": "mojang",
    "hearthkeeper": "bricks",
    "bladesong": "skull",
    "respawner": "creeper",
}


def block_color(reference: Optional[str]) -> DyeColor:
    """The dye colour closest to a block or item, from its ID"""
    if not reference:
        return FALLBACK_COLOR

    name = f"_{reference.split(':')[-1].lower()}_"

    for color in DYE_COLORS:
        if f"_{color}_" in name:
            return color

    for family, color in BLOCK_FAMILIES:
        if f"_{family}_" in name:
            return color

    return FALLBACK_COLOR


def top_dimension(dimensions: DimensionsOut) -> str:
    """`overworld`, `nether` or `end`. Ties go to the overworld, then the nether"""
    shares = [("overworld", dimensions.overworld), ("nether", dimensions.nether), ("end", dimensions.the_end)]
    return max(shares, key=lambda s: s[1])[0]


def peak_hour(hourly_seconds: list[int]) -> Optional[int]:
    if not any(hourly_seconds):
        return None

    return max(range(len(hourly_seconds)), key=lambda h: hourly_seconds[h])


def build_banner(title_key: TitleKey, data: RollbackDataOut) -> BannerOut:
    layers: list[BannerLayerOut] = []

    # Field: where the player spent their time
    dimension = top_dimension(data.dimensions)
    field_color: DyeColor = {"overworld": "green", "nether": "red", "end": "purple"}[dimension]
    dimension_name = {"overworld": "the Overworld", "nether": "the Nether", "end": "the End"}[dimension]
    layers.append(BannerLayerOut(slot="field", pattern="gradient_up", color=field_color,
                                 reason=f"You spent most of your time in {dimension_name}"))

    # Bend: miner or builder, coloured by what they mined or placed the most
    if data.mining.blocks_mined > data.building.blocks_placed:
        top = data.mining.ores[0] if data.mining.ores else (data.mining.top_blocks[0] if data.mining.top_blocks else None)
        layers.append(BannerLayerOut(slot="bend", pattern="diagonal_left",
                                     color=block_color(top.reference if top else None),
                                     reason="You mined more than you built"))
    else:
        top = data.building.palette[0] if data.building.palette else None
        layers.append(BannerLayerOut(slot="bend", pattern="diagonal_right",
                                     color=block_color(top.reference if top else None),
                                     reason="You built more than you mined"))

    # Chief: when in the day they usually played
    hour = peak_hour(data.playtime.hourly_seconds_utc)
    if hour is not None and (hour >= 20 or hour < 4):
        chief_color, when = "black", "at night"
    elif hour is not None and 4 <= hour < 12:
        chief_color, when = "yellow", "in the morning"
    else:
        chief_color, when = "orange", "in the afternoon and evening"
    layers.append(BannerLayerOut(slot="chief", pattern="stripe_top", color=chief_color,
                                 reason=f"You played most {when}"))

    # Bordure: daily quest dedication
    streak = data.quests.longest_daily_streak
    if streak >= STREAK_BORDER_DAYS:
        layers.append(BannerLayerOut(slot="bordure", pattern="curly_border", color="white",
                                     reason=f"You kept a {streak}-day daily quest streak"))
    else:
        layers.append(BannerLayerOut(slot="bordure", pattern="border", color="white",
                                     reason="Every banner needs a border"))

    # Charge: the title's emblem
    layers.append(BannerLayerOut(slot="charge", pattern=TITLE_CHARGES[title_key], color="white",
                                 reason=f"The emblem of the {TITLES_BY_KEY[title_key].name}"))

    return BannerOut(base=TITLE_BASE_COLORS[title_key], layers=layers)


# ---------- Hidden slides ----------

def hidden_slides(data: RollbackDataOut) -> list[str]:
    """Slide keys with too little data to be worth showing"""
    hidden = []

    if data.bestiary.kills == 0:
        hidden.append("bestiary")
    if data.dimensions.nether == 0 and data.dimensions.the_end == 0:
        hidden.append("dimensions")
    if len(data.crew.crew) < CREW_MIN_MATES:
        hidden.append("crew")
    if data.quests.completed == 0 and data.quests.dailies == 0:
        hidden.append("quests")
    if data.projects.joined == 0 and data.projects.created == 0:
        hidden.append("projects")

    return hidden
