"""A year of playing: when everyone was online, and what they did in the game."""
import math
import random
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import NamedTuple, Optional

import asyncpg

from dev_tools.fixtures.players import PLAYERS, Kind, Player

DAYS = 365

OVERWORLD, NETHER, END = "minecraft:overworld", "minecraft:nether", "minecraft:the_end"

# The chance to play on a normal day
_PLAYS: dict[Kind, float] = {"regular": 0.62, "occasional": 0.16, "newcomer": 0.7, "left": 0.3, "never_played": 0}
# How busy the server is in each month, from January to December
_SEASON = (1.1, 0.9, 0.8, 0.8, 0.7, 0.9, 1.3, 1.3, 0.7, 0.8, 0.9, 1.3)
# Everyone was away in these days, counted back from today
_QUIET_DAYS = range(140, 151)
# Online right now
ONLINE = (1, 4, 12, 27, 103)

# At least this long between two sessions
_BREAK = timedelta(minutes=5)

# Fewer than in the real game, to keep resetting fast
_ACTIONS_PER_HOUR = 25


class Interaction(NamedTuple):
    time: datetime
    thorny_id: int
    type: str
    dimension: str
    reference: str
    mainhand: Optional[str]
    coordinates: tuple[int, int, int]


class Session(NamedTuple):
    start: datetime
    end: datetime
    online: bool = False


@dataclass(frozen=True)
class Style:
    """What a player likes to do, as weights: mine, place, use and kill."""
    actions: tuple[int, int, int, int]
    dimensions: tuple[int, int, int] = (90, 8, 2)  # Overworld, Nether, End
    deaths_per_hour: float = 0.25
    roaming: int = 150  # How many blocks from home
    hour: int = 18  # When they usually start, in UTC


_STYLES = (
    Style((70, 12, 10, 8), hour=17),  # Miner
    Style((22, 62, 12, 4), deaths_per_hour=0.08, roaming=80),  # Builder
    Style((15, 8, 12, 65), deaths_per_hour=0.6, roaming=300, hour=19),  # Fighter
    Style((30, 20, 30, 20), roaming=1500, hour=15),  # Explorer
    Style((40, 15, 10, 35), (35, 60, 5), deaths_per_hour=0.5, hour=20),  # Lives in the Nether
    Style((25, 30, 40, 5), deaths_per_hour=0.05, roaming=60, hour=9),  # Farmer
    Style((35, 35, 15, 15), hour=23),  # Night owl
    Style((20, 35, 10, 35), (40, 5, 55), deaths_per_hour=0.4, hour=21),  # Lives in the End
)

_MINED = {
    OVERWORLD: (("stone", 34), ("deepslate", 22), ("dirt", 12), ("oak_log", 8), ("tuff", 5), ("sand", 5),
                ("coal_ore", 4), ("iron_ore", 3), ("deepslate_iron_ore", 2), ("deepslate_redstone_ore", 2),
                ("deepslate_gold_ore", 1), ("deepslate_diamond_ore", 1), ("lapis_ore", 1), ("wheat", 6)),
    NETHER: (("netherrack", 70), ("quartz_ore", 14), ("nether_gold_ore", 8), ("basalt", 7), ("ancient_debris", 1)),
    END: (("end_stone", 72), ("chorus_plant", 18), ("purpur_block", 10)),
}
_PLACED = {
    OVERWORLD: (("oak_planks", 20), ("stone_bricks", 18), ("cobblestone", 14), ("torch", 12), ("glass", 8),
                ("spruce_planks", 8), ("deepslate_tiles", 7), ("white_wool", 5), ("lantern", 4), ("wheat", 4)),
    NETHER: (("cobblestone", 60), ("torch", 20), ("blackstone", 20)),
    END: (("purpur_block", 50), ("end_bricks", 40), ("end_rod", 10)),
}
_USED = {
    OVERWORLD: (("chest", 40), ("crafting_table", 18), ("furnace", 14), ("oak_door", 12), ("barrel", 10),
                ("anvil", 4), ("enchanting_table", 2)),
    NETHER: (("chest", 80), ("lodestone", 20)),
    END: (("ender_chest", 70), ("chest", 30)),
}
_KILLED = {
    OVERWORLD: (("zombie", 30), ("skeleton", 24), ("creeper", 16), ("spider", 12), ("cow", 7), ("drowned", 5),
                ("enderman", 4), ("witch", 2)),
    NETHER: (("zombie_pigman", 38), ("magma_cube", 20), ("blaze", 18), ("piglin", 14), ("wither_skeleton", 8),
             ("ghast", 2)),
    END: (("enderman", 86), ("shulker", 14)),
}
# Some are a cause of damage, and some the mob that did it
_DEATHS = {
    OVERWORLD: (("fall", 30), ("minecraft:creeper", 22), ("minecraft:zombie", 14), ("minecraft:skeleton", 14),
                ("drowning", 8), ("lava", 8), ("suffocation", 4)),
    NETHER: (("lava", 50), ("minecraft:blaze", 20), ("fall", 15), ("minecraft:ghast", 15)),
    END: (("void", 60), ("minecraft:enderman", 25), ("fall", 15)),
}
# Mobs that only a few players ever find
_RARE_KILLS = ((7, "minecraft:warden"), (3, "minecraft:ender_dragon"), (9, "minecraft:wither"),
               (PLAYERS[0].thorny_id, "minecraft:elder_guardian"))

_TOOLS = {
    "mine": (("diamond_pickaxe", 50), ("netherite_pickaxe", 25), ("iron_pickaxe", 15), ("diamond_shovel", 10)),
    "use": ((None, 70), ("bread", 15), ("cooked_beef", 15)),
    "kill": (("diamond_sword", 50), ("netherite_sword", 25), ("bow", 15), ("iron_axe", 10)),
    "die": (("diamond_sword", 45), ("diamond_pickaxe", 30), (None, 25)),
}
_TABLES = {"mine": _MINED, "place": _PLACED, "use": _USED, "kill": _KILLED, "die": _DEATHS}

# Nobody gets past this, in any dimension
_BORDER = 4900

# Mining goes deep, everything else mostly happens on the surface
_HEIGHTS = {OVERWORLD: (62, 90), NETHER: (32, 100), END: (50, 75)}


def _pick(rng: random.Random, options: tuple[tuple[Optional[str], int], ...]) -> Optional[str]:
    return rng.choices([name for name, _ in options], [weight for _, weight in options])[0]


def _sessions(player: Player, style: Style, first: datetime, last: datetime, now: datetime) -> Iterator[Session]:
    """When the player was online, oldest first and never at the same time as another one of their sessions."""
    rng = random.Random(f"sessions {player.thorny_id}")
    online_since = now - timedelta(minutes=rng.randint(10, 100)) if player.thorny_id in ONLINE else None
    # Their other sessions end before the one they are in now
    last = min(last, online_since - _BREAK if online_since else now)
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    free_from = first

    for days_ago in range(DAYS, -1, -1):
        # Always the same number of rolls a day, so a day doesn't change the ones after it
        roll, again, jitter = rng.random(), rng.random(), rng.gauss(0, 1.8)
        lengths = [min(rng.lognormvariate(math.log(75), 0.7), 420) for _ in range(2)]
        if days_ago in _QUIET_DAYS:
            continue

        day = today - timedelta(days=days_ago)
        chance = _PLAYS[player.kind] * _SEASON[day.month - 1] * (1.3 if day.weekday() >= 5 else 1)
        if roll > chance:
            continue

        start = day + timedelta(hours=style.hour + jitter)
        for minutes in lengths if again < 0.25 else lengths[:1]:
            end = start + timedelta(minutes=minutes)
            if start >= free_from and end <= last:
                yield Session(start, end)
                free_from = end + _BREAK
            start = end + timedelta(minutes=40)

    if online_since:
        yield Session(online_since, now, online=True)


def _actions(player: Player, style: Style, sessions: list[Session], names: list[str]) -> Iterator[Interaction]:
    """What the player did in their sessions. `names` are the players who can kill them."""
    rng = random.Random(f"actions {player.thorny_id}")
    home = (rng.randint(-3000, 3000), rng.randint(-3000, 3000))

    for session in sessions:
        seconds = (session.end - session.start).total_seconds()
        dimension = rng.choices((OVERWORLD, NETHER, END), style.dimensions)[0]
        # The Nether is eight times smaller
        scale = 8 if dimension == NETHER else 1
        x = home[0] / scale + rng.gauss(0, style.roaming)
        z = home[1] / scale + rng.gauss(0, style.roaming)
        deaths = style.deaths_per_hour / _ACTIONS_PER_HOUR

        for moment in sorted(rng.random() for _ in range(int(seconds / 3600 * _ACTIONS_PER_HOUR))):
            x, z = (max(-_BORDER, min(_BORDER, position + rng.gauss(0, 4))) for position in (x, z))
            kind = "die" if rng.random() < deaths else rng.choices(("mine", "place", "use", "kill"), style.actions)[0]
            reference = _pick(rng, _TABLES[kind][dimension])
            y = rng.randint(*_HEIGHTS[dimension])
            if kind == "mine" and dimension == OVERWORLD:
                y = rng.randint(-58, -1) if "deepslate" in reference or reference == "tuff" else rng.randint(5, 75)

            if kind == "die":
                if rng.random() < 0.06:
                    reference = rng.choice(names)
            else:
                reference = f"minecraft:{reference}"
            tool = reference.removeprefix("minecraft:") if kind == "place" else _pick(rng, _TOOLS[kind])

            yield Interaction(
                session.start + timedelta(seconds=moment * seconds), player.thorny_id, kind, dimension, reference,
                f"minecraft:{tool}" if tool else None, (int(x), y, int(z)),
            )


async def load(connection: asyncpg.Connection, now: datetime) -> dict[int, list[Session]]:
    """Returns the sessions of everyone who played, by ThornyID."""
    users = {user["thorny_id"]: user for user in await connection.fetch(
        """SELECT thorny_id, join_date::timestamp AT TIME ZONE 'UTC' AS joined, active, last_message FROM users."user" """
    )}
    connections: list[tuple[datetime, str, int, bool]] = []
    interactions: list[Interaction] = []
    everyone: dict[int, list[Session]] = {}

    for index, player in enumerate(PLAYERS):
        if player.kind == "never_played":
            continue

        user = users[player.thorny_id]
        style = _STYLES[index % len(_STYLES)]
        # People who left stopped playing around their last message
        last = now if user["active"] else user["last_message"]
        sessions = everyone[player.thorny_id] = list(_sessions(player, style, user["joined"], last, now))

        for number, session in enumerate(sessions):
            connections.append((session.start, "connect", player.thorny_id, False))
            # The server once crashed while they were on, so nobody saw them leave
            crashed = player.kind == "regular" and number == 20
            if not session.online and not crashed:
                connections.append((session.end, "disconnect", player.thorny_id, False))
            # The game sometimes reports joining twice, and the second one is ignored
            if number % 40 == 39:
                connections.append((session.start + timedelta(seconds=2), "connect", player.thorny_id, True))

        names = [
            other.gamertag for other in PLAYERS
            if other.gamertag and other.guild_id == player.guild_id and other is not player
        ]
        actions = list(_actions(player, style, sessions, names))
        interactions += actions
        interactions += [
            actions[len(actions) // 2]._replace(type="kill", reference=mob, mainhand="minecraft:netherite_sword")
            for thorny_id, mob in _RARE_KILLS if thorny_id == player.thorny_id and actions
        ]

    # In the order in which they happened, so the ids are too
    await connection.copy_records_to_table(
        "connections", schema_name="events", columns=["time", "type", "thorny_id", "ignored"],
        records=sorted(connections),
    )
    await connection.copy_records_to_table(
        "interactions", schema_name="events", columns=list(Interaction._fields),
        records=sorted(interactions, key=lambda interaction: interaction.time),
    )
    return everyone
