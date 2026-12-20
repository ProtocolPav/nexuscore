"""
The pure parts of the Rollback (year in review): the year window, staleness, percentiles,
titles, banners and hidden slides. Nothing here touches the database.
"""
import math
import zlib
import re
from bisect import bisect_left
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Optional

from src.models.rollback import (
    BannerLayerOut,
    BannerOut,
    BannerSlot,
    CauseCount,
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
    TitleDefinition("deepslate_warden", "The Deepdelver", "blocks_mined",
                    lambda m: m.blocks_mined, _always, lambda v: f"Mined {int(v):,} blocks"),
    TitleDefinition("thornwright", "Thornwright", "blocks_placed",
                    lambda m: m.blocks_placed, _always, lambda v: f"Placed {int(v):,} blocks"),
    TitleDefinition("lantern_bearer", "Moonwatcher", "night_share",
                    lambda m: m.night_share, lambda m: m.playtime >= NIGHT_TITLE_MIN_SECONDS,
                    lambda v: f"Spent {_share(v)}% of your playtime under the moon"),
    TitleDefinition("cartographer", "Wayfinder", "chunks",
                    lambda m: m.chunks, _always, lambda v: f"Explored {int(v):,} chunks"),
    TitleDefinition("ember_walker", "Netherborn", "nether_share",
                    lambda m: m.nether_share, lambda m: m.total_actions >= DIMENSION_TITLE_MIN_ACTIONS,
                    lambda v: f"Did {_share(v)}% of everything in the Nether"),
    TitleDefinition("voidtouched", "Voidtouched", "end_share",
                    lambda m: m.end_share, lambda m: m.total_actions >= DIMENSION_TITLE_MIN_ACTIONS,
                    lambda v: f"Did {_share(v)}% of everything in the End"),
    TitleDefinition("questsworn", "Questsworn", "quests_completed",
                    lambda m: m.quests_completed, _always, lambda v: f"Completed {int(v):,} quests"),
    TitleDefinition("hearthkeeper", "Timekeeper", "playtime",
                    lambda m: m.playtime, _always, lambda v: f"Played for {int(v) // 3600:,} hours"),
    TitleDefinition("bladesong", "Mobslayer", "kills",
                    lambda m: m.kills, _always, lambda v: f"Slew {int(v):,} mobs"),
    TitleDefinition("respawner", "The Undying", "deaths",
                    lambda m: m.deaths, _always, lambda v: f"Died {int(v):,} times"),
]

# For players with nothing on record this year. Never won by ranking, so it has no percentile
FRESH_SPAWN = TitleDefinition("fresh_spawn", "Fresh Spawn", "none", lambda m: 0, _always,
                              lambda v: "Your Everthorn story is only just beginning")

TITLES_BY_KEY: dict[str, TitleDefinition] = {t.key: t for t in [*TITLES, FRESH_SPAWN]}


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
    metric and meet the title's minimums; with nothing at all, they are a Fresh Spawn.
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
        return TitleChoice(FRESH_SPAWN.key, 0, 0.0)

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

@dataclass(frozen=True)
class BannerDesign:
    name: str
    base: DyeColor
    # Bottom to top, as (pattern, colour). At most 6, the most a loom allows
    layers: tuple[tuple[str, DyeColor], ...]


# Hand-made designs per title. A player gets one of their title's variants, chosen by
# `design_for` so it stays the same every time their Rollback is recomputed
TITLE_DESIGNS: dict[str, list[BannerDesign]] = {
    "deepslate_warden": [
        BannerDesign("Diamond Vein", "gray", (("bricks", "black"), ("gradient", "black"), ("rhombus", "light_blue"),
                                              ("circle", "white"), ("border", "black"))),
        BannerDesign("Deep Dark", "black", (("gradient_up", "cyan"), ("small_stripes", "black"), ("circle", "cyan"),
                                            ("stripe_top", "black"), ("triangles_bottom", "gray"), ("border", "black"))),
    ],
    "thornwright": [
        BannerDesign("Brick Wall", "red", (("bricks", "light_gray"), ("gradient", "black"), ("border", "gray"))),
    ],
    "lantern_bearer": [
        BannerDesign("Moonrise", "blue", (("gradient", "black"), ("circle", "white"), ("stripe_bottom", "black"),
                                          ("triangles_bottom", "black"), ("border", "black"))),
        BannerDesign("Lantern", "black", (("gradient_up", "orange"), ("rhombus", "yellow"), ("circle", "white"),
                                          ("stripe_top", "gray"), ("border", "black"))),
        BannerDesign("Last Light", "purple", (("gradient_up", "orange"), ("gradient", "blue"), ("circle", "yellow"),
                                              ("half_horizontal_bottom", "black"), ("triangles_bottom", "black"))),
    ],
    "cartographer": [
        BannerDesign("Compass Rose", "white", (("cross", "light_gray"), ("straight_cross", "black"), ("rhombus", "red"),
                                               ("circle", "white"), ("border", "brown"))),
        BannerDesign("Far Peaks", "light_blue", (("gradient_up", "white"), ("triangles_bottom", "gray"),
                                                 ("triangle_bottom", "light_gray"), ("stripe_bottom", "green"),
                                                 ("gradient", "blue"))),
    ],
    "ember_walker": [
        BannerDesign("Soul Fire", "black", (("gradient_up", "blue"), ("triangle_bottom", "light_blue"),
                                            ("triangles_bottom", "cyan"), ("gradient", "black"), ("border", "black"))),
        BannerDesign("Wildfire", "black", (("gradient_up", "red"), ("triangles_bottom", "orange"),
                                           ("triangle_bottom", "yellow"), ("gradient", "black"), ("border", "black"))),
        BannerDesign("Crimson Forest", "red", (("gradient", "black"), ("triangles_bottom", "black"), ("flower", "magenta"),
                                               ("border", "black"))),
    ],
    "voidtouched": [
        BannerDesign("End Gateway", "black", (("gradient_up", "purple"), ("rhombus", "magenta"), ("circle", "black"),
                                              ("border", "black"))),
        BannerDesign("Outer Islands", "black", (("gradient", "purple"), ("triangles_bottom", "yellow"),
                                                ("stripe_bottom", "black"), ("circle", "white"), ("border", "black"))),
    ],
    "questsworn": [
        BannerDesign("North Star", "blue", (("gradient", "black"), ("cross", "white"), ("straight_cross", "yellow"),
                                            ("circle", "yellow"), ("border", "black"))),
        BannerDesign("Questmark", "white", (("stripe_top", "red"), ("stripe_bottom", "red"), ("rhombus", "yellow"),
                                            ("circle", "orange"), ("border", "red"))),
    ],
    "hearthkeeper": [
        BannerDesign("Hourglass", "black", (("triangle_top", "yellow"), ("triangle_bottom", "yellow"),
                                            ("stripe_top", "brown"), ("stripe_bottom", "brown"), ("border", "brown"))),
    ],
    "bladesong": [
        BannerDesign("Mob Bane", "black", (("gradient_up", "red"), ("skull", "white"), ("triangles_top", "black"),
                                           ("border", "black"))),
        BannerDesign("Blood Moon", "black", (("gradient_up", "red"), ("circle", "red"), ("triangles_bottom", "black"),
                                             ("stripe_bottom", "black"), ("border", "black"))),
    ],
    "respawner": [
        BannerDesign("Phoenix", "red", (("gradient_up", "yellow"), ("triangle_bottom", "orange"), ("flower", "yellow"),
                                        ("gradient", "black"), ("border", "black"))),
        BannerDesign("Gravestone", "black", (("stripe_center", "light_gray"), ("stripe_top", "light_gray"),
                                             ("gradient_up", "gray"), ("stripe_bottom", "green"), ("border", "black"))),
        BannerDesign("Creeper", "lime", (("gradient", "green"), ("creeper", "black"), ("border", "green"))),
    ],
    "fresh_spawn": [
        BannerDesign("Blank Canvas", "white", (("gradient_up", "light_gray"), ("border", "light_gray"))),
    ],
}


def design_for(title_key: str, thorny_id: int, year: int) -> BannerDesign:
    """
    The player's variant of their title's banner. A hash of the player and year, so it
    is spread evenly, never changes on a recompute, and can differ from year to year
    """
    designs = TITLE_DESIGNS[title_key]
    return designs[zlib.crc32(f"{year}:{thorny_id}".encode()) % len(designs)]


def _layer_reasons(title: TitleOut, data: RollbackDataOut) -> dict[str, str]:
    """
    What each layer stands for, shown as the player weaves it. The chief and bordure turn up
    on the quests and crew slides, so they are about quests and the crew
    """
    hours = data.playtime.total_seconds // 3600
    mined, placed = data.mining.blocks_mined, data.building.blocks_placed
    quests = data.quests.completed
    crew = len(data.crew.crew)

    return {
        "field": f"{hours:,} hours in Everthorn" if hours else "Your first steps in Everthorn",
        "bend": f"You mined {mined:,} blocks" if mined >= placed else f"You placed {placed:,} blocks",
        "chief": f"{quests:,} quests completed" if quests else "Quests still waiting for you",
        "bordure": f"Your crew of {crew}" if crew else "A lone wanderer",
        "accent": f"{data.bestiary.kills:,} mobs slain",
        "charge": title.reason,
    }


# Layer slots in weaving order. The last layer is always the charge: the title's own
LAYER_SLOTS: list[BannerSlot] = ["field", "bend", "chief", "bordure", "accent"]


def build_banner(title: TitleOut, data: RollbackDataOut, thorny_id: int, year: int) -> BannerOut:
    design = design_for(title.key, thorny_id, year)
    reasons = _layer_reasons(title, data)
    slots: list[BannerSlot] = [*LAYER_SLOTS[:len(design.layers) - 1], "charge"]

    layers = [
        BannerLayerOut(slot=slot, pattern=pattern, color=color, reason=reasons[slot])
        for slot, (pattern, color) in zip(slots, design.layers)
    ]
    return BannerOut(base=design.base, name=design.name, layers=layers)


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
