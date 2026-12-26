import asyncpg

from dev_tools.fixtures.insert import insert

# Pavel's Discord server for development, so this can't be a made-up id
GUILD_ID = 1213827104945471538
# To check that guilds can't see each other's data
OTHER_GUILD_ID = 100000000000000001

GUILDS = {
    GUILD_ID: ("Everthorn Dev", ("profile", "levels", "basic", "playtime", "beta", "everthorn")),
    OTHER_GUILD_ID: ("Rivermoor", ("profile", "levels", "basic")),
}


async def load(connection: asyncpg.Connection) -> None:
    await insert(connection, "guilds.guild", [
        {"guild_id": guild_id, "name": name} for guild_id, (name, _) in GUILDS.items()
    ])
    await insert(connection, "guilds.features", [
        {"guild_id": guild_id, "feature": feature}
        for guild_id, (_, features) in GUILDS.items()
        for feature in features
    ])
    # The size of the map in each dimension
    await insert(connection, "server.world", [
        {"guild_id": guild_id, "overworld_border": 10000, "nether_border": 5000, "end_border": 5000}
        for guild_id in GUILDS
    ])
