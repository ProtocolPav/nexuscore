"""
The test data in every new development database: a made-up server that is the same after each reset.

This repository is public, so nothing in here may come from real members.
"""
from datetime import datetime

import asyncpg

from dev_tools.fixtures import activity, clients, dailies, guilds, players, quests


async def load(connection: asyncpg.Connection, now: datetime) -> None:
    """Fills an empty, migrated database. Dates count back from `now`."""
    await guilds.load(connection)
    await clients.load(connection)
    await players.load(connection, now)
    await activity.load(connection, now)
    await quests.load(connection, now)
    await dailies.load(connection, now)
