"""Everyone in the made-up server. Names are written by hand, the rest is generated from a fixed seed."""
import random
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Literal, Optional

import asyncpg

from dev_tools.fixtures.guilds import GUILD_ID, OTHER_GUILD_ID
from dev_tools.fixtures.insert import insert

PAVEL_THORNY_ID = 7777
PAVEL_DISCORD_ID = 266202793143042048

# Real Discord IDs are this long too, but these are made up
_FIRST_DISCORD_ID = 100000000000001000
_FIRST_XUID = 1000000000001000

Kind = Literal["regular", "occasional", "newcomer", "left", "never_played"]


@dataclass(frozen=True)
class Player:
    thorny_id: int
    username: str
    gamertag: Optional[str]
    kind: Kind
    guild_id: int = GUILD_ID
    discord_id: Optional[int] = None  # Made up when empty
    role: str = "Dweller"
    patron: bool = False
    hidden: bool = False


PAVEL = Player(
    PAVEL_THORNY_ID, "protocolpav", "ProtocolPav", "regular", discord_id=PAVEL_DISCORD_ID, role="Owner", patron=True
)

PLAYERS = [
    PAVEL,

    # On most days
    Player(1, "mossy.lantern", "MossyLantern", "regular", role="Community Manager", patron=True),
    Player(2, "quillfeather", "Quillfeather", "regular", patron=True),
    Player(3, "copperkettle_", "CopperKettle", "regular"),
    Player(4, "brambleby", "Brambleby", "regular", patron=True),
    Player(5, "tundra.moth", "TundraMoth", "regular"),
    Player(6, "saltwick", "Saltwick", "regular"),
    Player(7, "oddment", "Oddment 77", "regular"),
    Player(8, "nettlesoup", "NettleSoup", "regular", hidden=True),
    Player(9, "harrowgate", "Harrowgate", "regular"),
    Player(10, "pebbleskip", "PebbleSkip", "regular"),

    # Every now and then
    Player(11, "vellichor", "Vellichor", "occasional"),
    Player(12, "tinbadger", "Tin Badger", "occasional"),
    Player(13, "marrowmint", "MarrowMint", "occasional", patron=True),
    Player(14, "foxglovey", "Foxglovey", "occasional"),
    Player(15, "inkwell_ivy", "InkwellIvy", "occasional"),
    Player(16, "barnacle.bo", "BarnacleBo", "occasional", hidden=True),
    Player(17, "duskhollow", "DuskHollow", "occasional"),
    Player(18, "wickerman88", "Wickerman88", "occasional"),
    Player(19, "larksong", "LarkSong", "occasional"),
    Player(20, "gravelgoose", "Gravel Goose", "occasional"),
    Player(21, "thistledown", "Thistledown", "occasional"),
    Player(22, "ember.finch", "EmberFinch", "occasional"),
    Player(23, "sootsprocket", "SootSprocket", "occasional"),
    # The longest names Discord and Xbox allow
    Player(24, "a_very_long_username_for_testing", "FifteenLetterss", "occasional"),

    # Joined in the last weeks
    Player(25, "clovermint", "CloverMint", "newcomer"),
    Player(26, "rustybucket", "Rusty Bucket", "newcomer"),
    Player(27, "puddlejumper", "PuddleJumper", "newcomer"),
    Player(28, "juniper.rye", "JuniperRye", "newcomer"),
    Player(29, "ochre", "Ochre", "newcomer"),

    # Not in the Discord server anymore
    Player(30, "hollowreed", "HollowReed", "left"),
    Player(31, "candlewax", "CandleWax", "left"),
    Player(32, "mistralwind", "MistralWind", "left", patron=True),
    Player(33, "peatbog", "PeatBog", "left"),
    Player(34, "yarrowroot", "YarrowRoot", "left"),
    Player(35, "zephyrine", "Zephyrine", "left", hidden=True),

    # Only on Discord
    Player(36, "just.lurking", None, "never_played"),
    Player(37, "bookish_bee", None, "never_played"),
    Player(38, "onlyhereforchat", None, "never_played"),
    Player(39, "nightowl", None, "never_played"),

    # The other guild. Quillfeather is in both, with the same Discord account
    Player(101, "quillfeather", "Quillfeather", "occasional", OTHER_GUILD_ID, _FIRST_DISCORD_ID + 2),
    Player(102, "river.otter", "RiverOtter", "regular", OTHER_GUILD_ID, role="Owner"),
    Player(103, "millstone", "Millstone", "regular", OTHER_GUILD_ID),
    Player(104, "ferrywoman", "Ferrywoman", "occasional", OTHER_GUILD_ID),
    Player(105, "reedwhistle", "ReedWhistle", "left", OTHER_GUILD_ID),
]

def discord_id_of(player: Player) -> int:
    return player.discord_id or _FIRST_DISCORD_ID + player.thorny_id


# Ranges to pick from: days since joining, level, balance, hours since the last message
_STATS: dict[Kind, tuple[tuple[int, int], tuple[int, int], tuple[int, int], tuple[int, int]]] = {
    "regular": ((300, 1500), (18, 60), (150, 4000), (1, 30)),
    "occasional": ((120, 1200), (4, 25), (0, 900), (24, 900)),
    "newcomer": ((2, 28), (0, 4), (0, 60), (1, 72)),
    "left": ((400, 1500), (2, 35), (0, 1200), (2000, 8000)),
    "never_played": ((30, 900), (0, 12), (0, 40), (5, 2000)),
}

_DIMENSIONS = ("minecraft:overworld", "minecraft:overworld", "minecraft:overworld", "minecraft:nether", "minecraft:the_end")

# At most 35 characters
_SLOGANS = (
    "One more block, then bed", "Will trade for honeycomb", "Lost, but scenic", "Dirt is a building material",
    "Ask me about my bees", "The roof is not finished", "I dug this hole myself", "Powered by sweet berries",
    "Never trust a quiet cave", "My boat, my rules",
)
_ABOUT = (
    "Mostly here to build. My storage room has been almost sorted for a year now.",
    "I like long walks, short tunnels and maps that make sense.",
    "Redstone by day, farming by night. If something is ticking, that was probably me.",
    "I collect every kind of flower and get lost on the way home.",
    "Fishing, chatting and the occasional dragon.",
    "I joined for the quests and stayed for the railways.",
)
_LORE = (
    "Arrived on a raft with a chicken and no explanation.",
    "Once ran an inn at the edge of the map. The inn is still there. The edge has moved.",
    "Speaks to villagers in a language only one of them understands.",
    "Was asked to guard a lighthouse for a week, eleven years ago.",
    "Draws maps of places that do not exist yet, and is usually right.",
)
_CHARACTER_NAMES = (
    "Aldous Fenn", "Maribel Stone", "Tobias Reed", "Isolde Marsh", "Corwin Ash", "Petra Vale", "Edda Thorne",
    "Rufus Hale", "Linnea Frost", "Osric Pike",
)
_RACES = ("Human", "Elf", "Dwarf", "Villager", "Piglin", "Allay")
_ROLES = ("Adventurer", "Cartographer", "Blacksmith", "Beekeeper", "Innkeeper", "Railway Engineer", "Sailor")
_ORIGINS = ("Earth-like Realm", "The Far Lands", "A Sunken City", "The Crimson Forest", "A Quiet Village")
_BELIEFS = ("Thorny Religion", "The Old Beacon", "Whatever the bees believe", "Nothing before breakfast")
_SKILLS = ("agility", "valor", "strength", "charisma", "creativity", "ingenuity")


def required_xp(level: int) -> int:
    """The XP needed to pass this level, added up in the same way as Thorny does."""
    return 100 + sum(step ** 2 * 4 + 50 * step + 100 for step in range(1, level + 1))


def _user(player: Player, now: datetime) -> dict[str, Any]:
    # A seed per player, so adding one doesn't change the others
    rng = random.Random(f"user {player.thorny_id}")
    joined, levels, balances, last_message = _STATS[player.kind]
    level = rng.randint(*levels)
    played = player.gamertag is not None
    # Pavel's birthday is left out on purpose
    has_birthday = rng.random() < 0.6 and player is not PAVEL

    return {
        "thorny_id": player.thorny_id,
        "user_id": discord_id_of(player),
        "guild_id": player.guild_id,
        "username": player.username,
        "join_date": (now - timedelta(days=rng.randint(*joined))).date(),
        "birthday": date(rng.randint(1990, 2007), rng.randint(1, 12), rng.randint(1, 28)) if has_birthday else None,
        "balance": rng.randint(*balances),
        "active": player.kind != "left",
        "role": player.role,
        "patron": player.patron,
        "level": level,
        "xp": rng.randint(required_xp(level - 1) if level else 0, required_xp(level) - 1),
        "required_xp": required_xp(level),
        "last_message": now - timedelta(hours=rng.randint(*last_message), minutes=rng.randint(0, 59)),
        "gamertag": player.gamertag,
        # People who left are taken off the whitelist
        "whitelist": player.gamertag if player.kind != "left" else None,
        "location": [rng.randint(-4000, 4000), rng.randint(-50, 140), rng.randint(-4000, 4000)] if played else None,
        "dimension": rng.choice(_DIMENSIONS) if played else None,
        "hidden": player.hidden,
        "xuid": str(_FIRST_XUID + player.thorny_id) if played and player is not PAVEL else None,
    }


def _profile(player: Player) -> Optional[dict[str, Any]]:
    """A filled in profile, or None for players who never changed theirs."""
    rng = random.Random(f"profile {player.thorny_id}")
    if player is not PAVEL and (player.kind in ("newcomer", "never_played") or rng.random() < 0.25):
        return None

    return {
        "thorny_id": player.thorny_id,
        "slogan": rng.choice(_SLOGANS),
        "aboutme": rng.choice(_ABOUT),
        "lore": rng.choice(_LORE),
        "character_name": rng.choice(_CHARACTER_NAMES),
        "character_age": rng.randint(16, 400),
        "character_race": rng.choice(_RACES),
        "character_role": rng.choice(_ROLES),
        "character_origin": rng.choice(_ORIGINS),
        "character_beliefs": rng.choice(_BELIEFS),
        **{skill: rng.randint(1, 6) for skill in _SKILLS},
    }


async def load(connection: asyncpg.Connection, now: datetime) -> None:
    await insert(connection, 'users."user"', [_user(player, now) for player in PLAYERS])

    profiles = {player.thorny_id: _profile(player) for player in PLAYERS}
    await insert(connection, "users.profile", [profile for profile in profiles.values() if profile])
    # The rest keep the texts that every new user starts with
    await insert(connection, "users.profile", [
        {"thorny_id": thorny_id} for thorny_id, profile in profiles.items() if not profile
    ])

    # The ids above were not handed out by the database, so tell it where to continue
    await connection.execute("""
        SELECT setval(pg_get_serial_sequence('users."user"', 'thorny_id'), max(thorny_id)) FROM users."user"
    """)
