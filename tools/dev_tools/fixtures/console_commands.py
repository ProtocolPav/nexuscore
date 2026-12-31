"""Commands sent through the website's server console, with every status."""
from datetime import datetime, timedelta

import asyncpg

from dev_tools.fixtures.insert import insert
from dev_tools.fixtures.players import PAVEL, PLAYERS, discord_id_of

_MOSSY = next(player for player in PLAYERS if player.username == "mossy.lantern")
_QUILL = next(player for player in PLAYERS if player.username == "quillfeather")
_OTTER = next(player for player in PLAYERS if player.username == "river.otter")

# Has signed in to the website, but was never on Everthorn
_STRANGER_DISCORD_ID = 100000000000009999

_NOT_RUNNING = "The server isn't running."
_NO_ANSWER = "Geode didn't answer in time, so the command may or may not have been sent."

# Hours ago, who, the command, its status and the error. Without a player, it's the stranger
COMMANDS = [
    (2900, PAVEL, "/gamerule playersSleepingPercentage 30", "sent", None),
    (1410, _MOSSY, "whitelist add CloverMint", "sent", None),
    (1409.9, _MOSSY, "whitelist add \"Rusty Bucket\"", "sent", None),
    (760, PAVEL, "say The server restarts in 5 minutes!", "sent", None),
    (759.9, PAVEL, "save hold", "unknown", _NO_ANSWER),
    (400, _QUILL, "/op Quillfeather", "rejected", None),
    (212, _MOSSY, "/time set day", "failed", _NOT_RUNNING),
    (211.5, _MOSSY, "/time set day", "sent", None),
    (96, None, "/op me", "rejected", None),
    (50, PAVEL, "say first line\nsay second line", "failed", "A command can't contain line breaks."),
    # Markup has to show up as text
    (30, _MOSSY, "/say <b>Market night</b> starts at 20:00 & <i>everyone</i> is welcome", "sent", None),
    (26, _MOSSY, "/give Brambleby minecraft:honeycomb 16", "sent", None),
    (3, PAVEL, "/tellraw @a {\"rawtext\":[{\"text\":\"§6§lQuest night!§r §7Meet at the town hall, bring food, a bed "
               "and something to write with. The first group leaves at 19:00 and the second one an hour later.\"}]}",
     "sent", None),
    # The website stopped before it could save the result
    (1, _MOSSY, "/weather clear", "pending", None),
    (20, _OTTER, "/say Only for the other guild", "sent", None),
]


async def load(connection: asyncpg.Connection, now: datetime) -> None:
    await insert(connection, "events.console_commands", [
        {
            "guild_id": (player or PAVEL).guild_id,
            "time": now - timedelta(hours=hours),
            "discord_id": discord_id_of(player) if player else _STRANGER_DISCORD_ID,
            "thorny_id": player.thorny_id if player else None,
            "command": command,
            "status": status,
            "error": error,
        }
        for hours, player, command, status, error in sorted(COMMANDS, key=lambda entry: -entry[0])
    ])
