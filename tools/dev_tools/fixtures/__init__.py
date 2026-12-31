"""
The test data in every new development database: a made-up server that is the same after each reset.

This repository is public, so nothing in here may come from real members.
"""
from datetime import datetime

import asyncpg

from dev_tools.fixtures import (
    activity, clients, console_commands, dailies, guilds, players, projects, quest_progress, quests, wiki,
)


async def load(connection: asyncpg.Connection, now: datetime) -> None:
    """Fills an empty, migrated database. Dates count back from `now`."""
    await guilds.load(connection)
    await clients.load(connection)
    await players.load(connection, now)
    await console_commands.load(connection, now)
    sessions = await activity.load(connection, now)
    everything = await quests.load(connection, now) + await dailies.load(connection, now)
    await quest_progress.load(connection, everything, sessions, now)
    await wiki.load(connection, now)
    await projects.load(connection, now)
