"""
The keys the apps sign in with during development.

They are public, so they must never be added to a database that others can reach.
"""
from dataclasses import dataclass
from typing import Optional

import asyncpg
from argon2 import PasswordHasher

from dev_tools.fixtures.guilds import GUILD_ID, OTHER_GUILD_ID
from dev_tools.fixtures.insert import insert
from src.models.auth import Scope


@dataclass(frozen=True)
class Client:
    name: str
    client_id: str
    secret: str
    guild_id: Optional[int]  # None for a master client, which can ask for a token for any guild
    scopes: tuple[Scope, ...]


_ADMIN = (Scope.ADMIN_CLIENTS, Scope.ADMIN_GUILDS)

# The apps only get the scopes of the routes they call, so a missing one shows up in development
CLIENTS = [
    Client(
        "Thorny", "10000000-0000-4000-8000-000000000001", "dev-only-thorny", None,
        (
            Scope.ADMIN_GUILDS, Scope.GUILDS_READ, Scope.GUILDS_WRITE,
            Scope.GUILDS_MEMBERS_READ, Scope.GUILDS_MEMBERS_WRITE,
            Scope.GUILDS_PROJECTS_READ, Scope.GUILDS_PROJECTS_WRITE,
            Scope.GUILDS_QUESTS_READ, Scope.GUILDS_QUESTS_WRITE,
            Scope.GUILDS_WIKI_READ,
        ),
    ),
    Client(
        "Everthorn Site", "10000000-0000-4000-8000-000000000002", "dev-only-everthorn-site", GUILD_ID,
        (
            Scope.GUILDS_READ,
            Scope.GUILDS_MEMBERS_READ, Scope.GUILDS_MEMBERS_WRITE,
            Scope.GUILDS_PROJECTS_READ, Scope.GUILDS_PROJECTS_WRITE,
            Scope.GUILDS_PINS_READ, Scope.GUILDS_PINS_WRITE,
            Scope.GUILDS_QUESTS_READ, Scope.GUILDS_QUESTS_WRITE,
            Scope.GUILDS_WIKI_READ, Scope.GUILDS_WIKI_WRITE,
            Scope.SERVER_CONSOLE_READ, Scope.SERVER_CONSOLE_WRITE,
        ),
    ),
    Client(
        "Geode", "10000000-0000-4000-8000-000000000003", "dev-only-geode", GUILD_ID,
        (Scope.GUILDS_READ, Scope.GUILDS_MEMBERS_WRITE),
    ),
    Client(
        "Amethyst", "10000000-0000-4000-8000-000000000004", "dev-only-amethyst", GUILD_ID,
        (
            Scope.GUILDS_READ, Scope.GUILDS_WRITE,
            Scope.GUILDS_MEMBERS_READ, Scope.GUILDS_MEMBERS_WRITE,
            Scope.GUILDS_QUESTS_READ, Scope.GUILDS_QUESTS_WRITE,
        ),
    ),
    Client(
        "Other Guild", "10000000-0000-4000-8000-000000000005", "dev-only-other-guild", OTHER_GUILD_ID,
        tuple(scope for scope in Scope if scope not in _ADMIN),
    ),
    # Can do everything, for trying things out
    Client(
        "Master Client", "6b7b4385-85e5-46e2-a03f-45af82fb7286",
        "67VCz1WggVBZ6vatkZNhKmg7iKTtmlLSv0oZyd1o5DUHSUPQG2vxQsOFcROfh4LV", None, tuple(Scope),
    ),
    Client(
        "Dev Server Key", "ffcafb02-3af2-40e2-8e62-93b6a49ee415",
        "Qe79W9buJYRGdWMuXBkRbk_9coAlcN4AvGCiXoc5z4ior0sxxhb5NI5SD12tQB1T", GUILD_ID,
        tuple(scope for scope in Scope if scope not in _ADMIN),
    ),
]


async def load(connection: asyncpg.Connection) -> None:
    hasher = PasswordHasher()
    await insert(connection, "auth.clients", [
        {
            "client_id": client.client_id,
            "client_name": client.name,
            "hashed_key": hasher.hash(client.secret),
            "tier": "guild" if client.guild_id else "master",
            "guild_id": client.guild_id,
            "scopes": [scope.value for scope in client.scopes],
        }
        for client in CLIENTS
    ])
