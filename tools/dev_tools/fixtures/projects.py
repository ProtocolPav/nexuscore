"""The projects with their wiki pages, and the pins on the map."""
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional

import asyncpg

from dev_tools.fixtures.guilds import GUILD_ID, OTHER_GUILD_ID
from dev_tools.fixtures.insert import insert
from dev_tools.fixtures.players import PAVEL_THORNY_ID
from dev_tools.fixtures.wiki import Page, store
from src.models.projects.project import ProjectIn
from src.models.projects.status import StatusEnum
from src.repositories.project import ProjectRepository
from src.services.project import PROJECT_WIKI_CATEGORY, PUBLISHED_STATUSES, slugify

OVERWORLD, NETHER, END = "minecraft:overworld", "minecraft:nether", "minecraft:the_end"
PENDING, ONGOING, COMPLETED, ABANDONED = (
    StatusEnum.pending, StatusEnum.active, StatusEnum.completed, StatusEnum.inactive,
)
TOWN_HALL_PIN = "Town Hall"

# Name, type (relic is a landmark), coordinates, description and dimension
PINS = [
    (TOWN_HALL_PIN, "relic", (24, 74, -18), "The second one. Please close the door behind you.", OVERWORLD),
    ("Spawn", "relic", (0, 72, 0), "Where everybody starts.", OVERWORLD),
    ("The Thorn", "relic", (31, 73, -40), "The stump of the thorn that the founders planted.", OVERWORLD),
    ("Lanternport Lighthouse", "relic", (846, 98, -372), "Has a pond on the top floor. Don't ask.", OVERWORLD),
    ("The Old Keep", "relic", (1875, 92, 1420), "A burned castle with warm cellars.", OVERWORLD),
    ("The Quiet Quarry", "relic", (-1240, 41, 655), "53 blocks deep. Bring a friend.", OVERWORLD),
    ("Nether Fortress", "relic", (210, 64, -95), "The one with the good bridge.", NETHER),
    ("The First Gateway", "relic", (96, 75, 0), "Opened on the first evening in the End.", END),
    ("Community Farm", "farm", (-160, 70, 210), "Wheat, carrots and potatoes for everyone. Replant what you take.", OVERWORLD),
    ("Iron Farm", "farm", (-310, 80, 95), "The villagers are fine. They are paid in bread.", OVERWORLD),
    ("Honey Hill", "farm", (402, 88, 530), "Thirty-two hives. Walk slowly.", OVERWORLD),
    ("Squid Pond", "farm", (690, 58, -505), "Ink, and glow ink on good days.", OVERWORLD),
    ("Gold Farm", "farm", (-75, 122, 48), "On the roof of the Nether. Wear a golden helmet.", NETHER),
    ("Enderman Farm", "farm", (-210, 12, 160), "From level 0 to 30 in a few minutes.", END),
    ("Copper Kettle Tea House", "shop", (798, 69, -322), "Potions, stews and gossip.", OVERWORLD),
    ("Saltwick's Fish", "shop", (830, 66, -351), "Fresh, dried and suspiciously cheap.", OVERWORLD),
    ("Brambleby Building Supplies", "shop", (52, 71, -88), "Stone, glass and planks by the shulker box.", OVERWORLD),
    ("The Book Nook", "shop", (-22, 72, 64), "Enchanted books, sorted by smell.", OVERWORLD),
    ("Warm Goods", "shop", (12, 70, -9), "Quartz, glowstone and wart. Next to the hub.", NETHER),
    ("Last Chance", "shop", (110, 62, 12), "Ender pearls, and slow falling potions for a very fair price.", END),
]


@dataclass(frozen=True)
class Project:
    name: str
    owner: int
    coordinates: tuple[int, int, int]
    description: str
    body: str
    # When it got each status, in days before today
    history: list[tuple[StatusEnum, int]]
    members: list[int] = field(default_factory=list)
    dimension: str = OVERWORLD
    pin: Optional[str] = None
    tags: list[str] = field(default_factory=list)
    versions: int = 1
    views: int = 0
    guild_id: int = GUILD_ID


PROJECTS = [
    Project(
        "Town Hall", 3, (24, 74, -18), "A new Town Hall, with doors that close.",
        """
Our second Town Hall. Read [The Great Creeper Incident](/wiki/the_great_creeper_incident) to find out about the first.

## Inside

- The council room, with one chair more than there are council members
- The archive
- A cat on every floor

## Building it

It took eleven people and two months. The clock is five minutes slow, and everyone has agreed to leave it that way.
""",
        [(PENDING, 270), (ONGOING, 265), (COMPLETED, 205)], [1, 4, 8, PAVEL_THORNY_ID], pin=TOWN_HALL_PIN,
        tags=["town", "season 1"], versions=4, views=820,
    ),
    Project(
        "Community Farm", 2, (-160, 70, 210), "Food for everyone who replants what they take.",
        """
A farm that belongs to nobody, and is used by everybody.

| Field | Crop |
|---|---|
| North | Wheat |
| East | Carrots |
| South | Potatoes |
| West | Pumpkins, guarded by [Old Marrow](/wiki/old_marrow) |

!!! 🌱 Replant what you take. The farm has a very good memory.
""",
        [(PENDING, 250), (ONGOING, 246), (COMPLETED, 190)], [12, 21], tags=["farming"], versions=3, views=411,
    ),
    Project(
        "Lanternport Harbour", 4, (812, 67, -340), "Four new piers, a crane and a place for the big ships.",
        """
The old harbour has room for six boats, and we have forty. This project adds four piers and a crane.

## Progress

- [x] First pier
- [x] Second pier, with the harbour master's office
- [ ] Third pier
- [ ] Fourth pier
- [ ] The crane

## Helping out

We mostly need spruce logs. Put them in the barrels at the first pier.
""",
        [(PENDING, 160), (ONGOING, 152)], [6, 10, 14, PAVEL_THORNY_ID], tags=["lanternport", "harbour"], versions=6,
        views=530,
    ),
    Project(
        "Grand Railway", 7, (60, 70, 45), "A railway that connects every town, sooner or later.",
        """
[TOC]

## The lines

| Line | From | To | State |
|---|---|---|---|
| Green | Spawn | Lanternport | Open |
| Blue | Spawn | Quiet Quarry | Open, bring a light |
| Red | Spawn | Skyfall Ridge | Half open, which half depends on the weather |

## Rules

Please read [Railway Etiquette](/wiki/railway_etiquette).

## What it costs

Every hundred blocks needs about 90 rails, 10 powered rails and one argument about the route.
""",
        [(PENDING, 230), (ONGOING, 221)], [1, 3, 9, 18, PAVEL_THORNY_ID], tags=["railway", "travel"], versions=7, views=688,
    ),
    Project(
        "Skyfall Observatory", PAVEL_THORNY_ID, (-420, 168, -1980), "A telescope on the highest mountain of the map.",
        """
A round tower with a copper dome, on the southern peak of [Skyfall Ridge](/wiki/skyfall_ridge). The dome will be green by the time we finish.

## Plans

1. The tower
2. The dome
3. A telescope made of amethyst and optimism

> If you can see the town from here, the town can see your unfinished roof.
""",
        [(PENDING, 88), (ONGOING, 80)], [5, 14], tags=["mountains"], versions=4, views=267,
    ),
    Project(
        "Nether Hub", 9, (8, 70, -4), "One portal room with tunnels to everywhere.",
        """
Eight tunnels, one room, and signs that everybody can read.

- **Blue:** Lanternport
- **Green:** Community Farm
- **Red:** the fortress
- **Black:** we don't talk about the black tunnel
""",
        [(PENDING, 140), (ONGOING, 138)], [6, 11], NETHER, tags=["nether", "travel"], versions=3, views=349,
    ),
    Project(
        "Mushroom Quarter", 8, (-615, 66, 980), "A neighbourhood in which every house is a mushroom.",
        "Six houses are finished, and three of them have a door. The biggest mushroom will become an inn.",
        [(PENDING, 41), (ONGOING, 33)], [2, 27], tags=["town"], versions=2, views=96,
    ),
    Project(
        "End Gateway", 6, (96, 75, 0), "A safe bridge and a waiting room at the first gateway.",
        """
The waiting room has beds. **Do not use the beds.**

The bridge is three blocks wide and has railings, because we have learned.
""",
        [(PENDING, 125), (ONGOING, 120), (COMPLETED, 71)], [10, 24], END, tags=["the end"], versions=2, views=174,
    ),
    Project(
        "Glass Cathedral", 5, (1320, 81, -760), "A cathedral made of nothing but glass and light.",
        "We need about nine thousand blocks of glass, and somebody who is good at asking for sand.",
        [(PENDING, 6)], tags=["building"],
    ),
    Project(
        "Underwater Museum", 28, (1010, 34, -515), "A museum about shipwrecks, inside of a shipwreck.",
        "The first exhibit will be the museum itself.",
        [(PENDING, 1)], tags=["ocean"],
    ),
    Project(
        "Giant Chicken", 30, (-890, 71, -240), "A chicken, 60 blocks high. No further questions.",
        "The legs are finished. They are very good legs.\n\n*The builder has left the server, but the legs stay.*",
        [(PENDING, 300), (ONGOING, 297), (ABANDONED, 215)], [13], tags=["art"], versions=2, views=903,
    ),
    Project(
        "The Endless Staircase", 33, (-395, 90, -1890), "A staircase to the highest point of the world.",
        "It has an end, but nobody has carried enough stone to reach it.",
        [(PENDING, 200), (ONGOING, 196), (ABANDONED, 101)], tags=["mountains"], versions=1, views=145,
    ),
    Project(
        "River Lock", 103, (300, 63, 860), "A lock, so boats can go up the river.",
        "The gates open. Now they also need to close.",
        [(PENDING, 45), (ONGOING, 40)], [102], guild_id=OTHER_GUILD_ID, views=12,
    ),
]


async def load(connection: asyncpg.Connection, now: datetime) -> None:
    await insert(connection, "projects.pins", [
        {"name": name, "pin_type": kind, "coordinates": coordinates, "description": description, "dimension": dimension}
        for name, kind, coordinates, description, dimension in PINS
    ])
    pins = {pin["name"]: pin["id"] for pin in await connection.fetch("SELECT id, name FROM projects.pins")}

    for project in sorted(PROJECTS, key=lambda project: -project.history[0][1]):
        started = project.history[0][1]
        page_id = await store(connection, project.guild_id, Page(
            slug=slugify(project.name), title=project.name, summary=project.description, category=PROJECT_WIKI_CATEGORY,
            author=project.owner, created=started, body=project.body, tags=project.tags, versions=project.versions,
            views=project.views, published=any(status in PUBLISHED_STATUSES for status, _ in project.history),
        ), now)
        stored = await ProjectRepository.create(project.guild_id, ProjectIn(
            owner_id=project.owner, coordinates=list(project.coordinates), description=project.description,
            dimension=project.dimension, name=project.name, pin_id=pins[project.pin] if project.pin else None,
        ), page_id, connection)

        status, days_ago = project.history[-1]
        await connection.execute(
            "UPDATE projects.project SET started_on = $1, completed_on = $2 WHERE project_id = $3",
            (now - timedelta(days=started)).date(),
            (now - timedelta(days=days_ago)).date() if status == COMPLETED else None, stored.project_id,
        )
        # The owner is a member already, and it was created as pending
        if project.members:
            await insert(connection, "projects.members", [
                {"project_id": stored.project_id, "user_id": member} for member in project.members
            ])
        await connection.execute("DELETE FROM projects.status WHERE project_id = $1", stored.project_id)
        await insert(connection, "projects.status", [
            {"project_id": stored.project_id, "status": status.value, "since": now - timedelta(days=days_ago)}
            for status, days_ago in project.history
        ])
