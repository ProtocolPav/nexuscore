"""The quests of the made-up server, written by hand. Together they use everything that a quest can have."""
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID

import asyncpg

from dev_tools.fixtures.guilds import GUILD_ID, OTHER_GUILD_ID
from dev_tools.fixtures.players import PAVEL_THORNY_ID
from dev_tools.fixtures.quest_parts import (
    damaged, deaths, enchanted, event, item, kill, location, lore, mainhand, mine, named, natural, nugs, objective,
    potion, random_enchantments, timer, visit, waypoints,
)
from src.models.quests.objective import ObjectiveDB, ObjectiveIn
from src.models.quests.quest import QuestDB, QuestIn
from src.repositories.quests.objective import ObjectiveRepository
from src.repositories.quests.quest import QuestRepository
from src.repositories.quests.reward import RewardRepository


@dataclass(frozen=True)
class Quest:
    title: str
    quest_type: str
    starts: int  # In days from today, so finished and running quests start at a negative number
    days: int  # How long it runs
    description: str
    objectives: list[ObjectiveIn]
    tags: list[str] = field(default_factory=list)
    created_by: int = 1
    guild_id: int = GUILD_ID
    edited: bool = False


@dataclass(frozen=True)
class StoredQuest:
    quest: QuestDB
    objectives: list[ObjectiveDB]


LANTERNPORT = (812, 67, -340)
QUARRY = (-1240, 41, 655)
OLD_KEEP = (1875, 92, 1420)
OBSERVATORY = (-420, 168, -1980)

QUESTS = [
    # ---------- Story ----------
    Quest(
        "The Lantern Road", "story", -330, 40,
        "The road to Lanternport has gone dark. Someone, or something, is putting out the lanterns one by one. "
        "Follow the road and find out who prefers the night.",
        [
            objective("Walk to the first dark lantern", [visit("the first dark lantern", (120, 71, -60))], [nugs(20)],
                      waypoints((120, 71, -60))),
            objective("Clear the road", [kill("zombie", 15), kill("skeleton", 10)], [nugs(40)]),
            objective("Light the lanterns again", [event("lantern_lit", 6)],
                      [nugs(60), item("lantern", 16)], waypoints((120, 71, -60), (480, 69, -190), LANTERNPORT)),
        ],
        ["Lanternport", "Season 1"],
    ),
    Quest(
        "The Drowned Bell", "story", -240, 35,
        "On quiet nights the harbour bell rings, although it sank eighty years ago. The Lamplighter would like it to stop. "
        "The bell, reportedly, would not.",
        [
            objective("Talk to the Lamplighter", [event("lamplighter_talk")], [], waypoints(LANTERNPORT, kind="question")),
            objective("Fight your way to the wreck", [kill("drowned", 20)], [nugs(50)],
                      location((905, 48, -410), 60, 25), deaths(3)),
            objective("Stay with the bell until it is quiet", [visit("the sunken bell", (905, 39, -410), 8, 6, 60)],
                      [nugs(100), item("trident", 1, "The Bell Ringer", enchanted("channeling", 1), damaged(0.35),
                                       named("The Bell Ringer"), lore("It hums when it rains."))]),
        ],
        ["Lanternport", "Ocean"], created_by=PAVEL_THORNY_ID,
    ),
    Quest(
        "Ashes of the Old Keep", "story", -110, 45,
        "The Old Keep burned down before anyone wrote down why. Its cellars are open again, and still warm.",
        [
            objective("Find the way into the cellars", [visit("the cellar stairs", OLD_KEEP, 10)], [nugs(20)]),
            objective("Dig through the ash, in this order", [mine("gravel", 40), mine("soul_sand", 20), mine("obsidian", 4)],
                      [nugs(60)], location((1875, 60, 1420)), logic="sequential"),
            objective("Defeat what kept it warm", [kill("blaze", 12)], [nugs(80), item("blaze_rod", 8)],
                      deaths(2), timer(25)),
            objective("Bring the keeper's ring back to town", [event("ring_returned")],
                      [nugs(120), item("netherite_scrap", 2)]),
        ],
        ["Old Keep"],
    ),
    Quest(
        "The Hollow Crown", "story", -75, 150,
        "Five shards, five places, and one crown that nobody is supposed to wear. This is a long journey, so take your time. "
        "The crown has waited for three hundred years and can wait a little longer.",
        [
            objective("Find the first shard in the quarry", [mine("deepslate", 128), mine("tuff", 64)], [nugs(80)],
                      location(QUARRY, 80, 60), natural()),
            objective("Take the second shard from the Nether",
                      [kill("wither_skeleton", 12), kill("piglin", 20), kill("magma_cube", 20)], [nugs(100)], any_of=30),
            objective("Read the stars for the third shard", [visit("the observatory", OBSERVATORY, 12, 10, 120)],
                      [nugs(60), item("spyglass", 1, "Stargazer")], waypoints(OBSERVATORY)),
            objective("Win the fourth shard with an empty stomach and a stone sword", [kill("spider", 40)], [nugs(100)],
                      mainhand("stone_sword"), deaths(5, fail=False)),
            objective("Put the crown back together", [event("crown_restored")],
                      [nugs(500), item("golden_helmet", 1, "The Hollow Crown", enchanted("protection", 4),
                                       enchanted("unbreaking", 3), named("The Hollow Crown"),
                                       lore("Heavy, for something so empty.", "Do not wear at dinner."))]),
        ],
        ["Long-term", "Season 2"], created_by=PAVEL_THORNY_ID, edited=True,
    ),
    Quest(
        "The Last Beacon", "story", 12, 40,
        "North of the ridge a single beacon still burns. Nobody lit it, and nobody has dared to put it out.",
        [
            objective("Cross Skyfall Ridge", [visit("the far side of the ridge", (-700, 140, -2600), 40)], [nugs(50)]),
            objective("Guard the beacon", [kill("phantom", 10)], [nugs(150), item("beacon")], timer(30, fail=False)),
        ],
        ["Season 2"],
    ),

    # ---------- Side ----------
    Quest(
        "Bees in the Belfry", "side", -300, 30,
        "The bell tower is full of bees. They pay no rent, they ring the bell at five in the morning, and everyone loves them.",
        [
            objective("Collect flowers for the new hive", [mine("poppy", 8), mine("dandelion", 8), mine("cornflower", 8)],
                      [nugs(25)], any_of=16),
            objective("Move the bees", [event("hive_moved", 3)], [nugs(45), item("honey_bottle", 6)]),
        ],
        ["Bees", "Peaceful"], created_by=2,
    ),
    Quest(
        "A Letter to Nowhere", "side", -260, 25,
        "The post office found a letter from last century. The address says 'Nowhere, second door on the left'.",
        [
            objective("Pick up the letter", [event("letter_taken")]),
            objective("Deliver it", [visit("the door in the desert", (2210, 70, -1105), 6)],
                      [nugs(70), item("paper", 1, "A Reply", named("A Reply"), lore("Finally. Send bread."))]),
        ],
        ["Exploration"], created_by=2,
    ),
    Quest(
        "The Miller's Debt", "side", -200, 28,
        "The miller owes forty bags of wheat to somebody with a very large hat. Help out before the hat comes back.",
        [
            objective("Harvest wheat", [mine("wheat", 200)], [nugs(60)]),
            objective("Hand over the bags", [event("bags_delivered", 4)], [nugs(40), item("bread", 32)]),
        ],
        ["Farming"],
    ),
    Quest(
        "Salt and Iron", "side", -165, 24,
        "The smith needs iron, and the cook needs salt. They only have one mine and are no longer speaking to each other.",
        [
            objective("Mine iron", [mine("iron_ore", 24), mine("deepslate_iron_ore", 24)], [nugs(50)], natural(), any_of=32),
            objective("Mine something that looks like salt", [mine("diorite", 64)],
                      [nugs(30), item("iron_pickaxe", 1, None, random_enchantments(5, 15))]),
        ],
        ["Mining"],
    ),
    Quest(
        "Ghosts of the Quarry", "side", -125, 30,
        "The miners say the quarry is haunted. The foreman says it is the wind. The wind has asked not to be involved.",
        [
            objective("Listen at the bottom of the quarry", [visit("the quarry floor", (-1240, -12, 655), 20, 8, 45)],
                      [nugs(30)]),
            objective("Survive the night shift", [kill("skeleton", 25), kill("zombie", 25)],
                      [nugs(90), item("potion", 2, "Night Shift Tea", potion("long_nightvision"))],
                      location((-1240, -12, 655), 60, 30), deaths(1), timer(20)),
        ],
        ["Quarry", "Hard"], created_by=PAVEL_THORNY_ID,
    ),
    Quest(
        "The Cartographer's Apprentice", "side", -50, 120,
        "The cartographer's last apprentice walked off the edge of the map. There is an opening. "
        "Visit all the corners of the world, whenever you happen to be near one.",
        [
            objective("Visit the northern and southern corners",
                      [visit("the northern marker", (0, 80, -4500), 50), visit("the southern marker", (0, 80, 4500), 50)],
                      [nugs(120), item("map", 4)]),
            objective("Visit the eastern and western corners",
                      [visit("the eastern marker", (4500, 80, 0), 50), visit("the western marker", (-4500, 80, 0), 50)],
                      [nugs(120), item("elytra", 1, None, enchanted("mending", 1), damaged(0.8))]),
        ],
        ["Long-term", "Exploration"], created_by=2,
    ),
    Quest(
        "Trouble at the Docks", "side", -12, 26,
        "Crates keep disappearing from the docks. The dockmaster suspects smugglers. The smugglers suspect the drowned.",
        [
            objective("Search the crates", [event("crate_searched", 5)], [nugs(30)], location(LANTERNPORT, 50, 15)),
            objective("Chase them off", [kill("drowned", 15), kill("pillager", 10)], [nugs(70)], deaths(4)),
            objective("Report to the dockmaster", [event("dockmaster_report")], [nugs(50), item("cooked_cod", 24)]),
        ],
        ["Lanternport"],
    ),
    Quest(
        "Night Market", "side", -5, 16,
        "Once a season, traders set up their stalls at midnight. They buy strange things and don't ask questions.",
        [
            objective("Bring something from three different monsters",
                      [kill("spider", 6), kill("creeper", 6), kill("enderman", 3)],
                      [nugs(80), item("splash_potion", 3, None, potion("strong_healing", "ThrownSplash"))]),
        ],
        ["Event"], created_by=2, edited=True,
    ),
    Quest(
        "The Frozen Orchard", "side", 6, 30,
        "The apple trees on the hill froze overnight, in full bloom. The gardener would like an explanation, or an axe.",
        [
            objective("Break the ice", [mine("packed_ice", 48), mine("blue_ice", 8)], [nugs(50)], mainhand("iron_pickaxe")),
            objective("Warm up the trees", [event("tree_warmed", 8)], [nugs(60), item("golden_apple", 3)]),
        ],
        ["Winter"],
    ),

    # ---------- Minor ----------
    Quest(
        "Firewood for Winter", "minor", -345, 21, "It is going to be a long winter, and the town hall has a very big fireplace.",
        [objective("Chop wood", [mine("oak_log", 64), mine("spruce_log", 64)], [nugs(30)], any_of=96)], ["Winter"],
    ),
    Quest(
        "Rat Problem", "minor", -280, 14, "There are no rats in Minecraft, so these are silverfish. The baker calls them rats anyway.",
        [objective("Clear the bakery cellar", [kill("silverfish", 20)], [nugs(35), item("bread", 12)], timer(10))],
    ),
    Quest(
        "Sweet Tooth", "minor", -215, 14, "The baker promised three hundred cookies by Friday. It is Friday.",
        [objective("Get ingredients", [mine("cocoa", 30), mine("wheat", 60)], [nugs(30), item("cookie", 32)])],
        ["Farming"], created_by=2,
    ),
    Quest(
        "Glass Half Full", "minor", -180, 14, "The new cathedral needs windows. A lot of windows.",
        [objective("Dig sand", [mine("sand", 256)], [nugs(40)], mainhand("diamond_shovel"))],
    ),
    Quest(
        "Lost Sheep", "minor", -95, 18, "Eleven sheep left the field and only ten came back.",
        [objective("Find the missing sheep", [visit("the sheep", (640, 78, 215), 25)], [nugs(25), item("white_wool", 11)],
                   waypoints((640, 78, 215), kind="question"))],
        ["Peaceful"],
    ),
    Quest(
        "Clear the Mineshaft", "minor", -10, 21, "The old mineshaft would make a great shortcut, if it wasn't for the residents.",
        [objective("Remove the cobwebs and what made them", [kill("cave_spider", 15)], [nugs(40), item("rail", 32)],
                   deaths(3))],
        ["Mining"],
    ),
    Quest(
        "Road Repairs", "minor", -4, 14, "Potholes, creeper holes and one hole that nobody wants to talk about.",
        [objective("Collect gravel", [mine("gravel", 128)], [nugs(30)], display="Dig up 128 gravel for the road")],
    ),
    Quest(
        "Spring Cleaning", "minor", 20, 14, "Everybody has at least one chest full of rotten flesh. It is time.",
        [objective("Bring your junk to the pit", [event("junk_dropped", 10)], [nugs(30)])], ["Peaceful"], created_by=2,
    ),

    # ---------- Weekly ----------
    Quest(
        "Creeper Week", "weekly", -84, 7, "They come in peace. Then they come in pieces.",
        [objective("Defeat creepers", [kill("creeper", 50)], [nugs(100), item("music_disc_13")])], ["Weekly"],
    ),
    Quest(
        "Deep Dive", "weekly", -63, 7, "Everything worth finding is below zero this week.",
        [objective("Mine ores in the deep dark", [mine("deepslate_diamond_ore", 10), mine("deepslate_redstone_ore", 40),
                                                 mine("deepslate_gold_ore", 20)], [nugs(120)], natural(), any_of=40)],
        ["Weekly", "Mining"],
    ),
    Quest(
        "Nether Run", "weekly", -42, 7, "Pack light, bring gold, and don't look anyone in the eye.",
        [
            objective("Reach the fortress", [visit("the fortress", (210, 64, -95), 30)], [nugs(30)],
                      waypoints((210, 64, -95), dimension="nether")),
            objective("Fight your way through", [kill("blaze", 15), kill("ghast", 3)], [nugs(110)], deaths(3)),
        ],
        ["Weekly", "Nether"],
    ),
    Quest(
        "Harvest Week", "weekly", -21, 7, "The fields are full and the barns are empty. Somebody should fix that.",
        [objective("Harvest crops", [mine("wheat", 150), mine("carrots", 100), mine("potatoes", 100)],
                   [nugs(100), item("golden_carrot", 16)], any_of=250)],
        ["Weekly", "Farming"], created_by=2,
    ),
    Quest(
        "Bone Collector", "weekly", -3, 7, "The dog has a birthday, and very high expectations.",
        [objective("Defeat skeletons with a bow", [kill("skeleton", 40)],
                   [nugs(100), item("bow", 1, "Good Boy", enchanted("power", 3), named("Good Boy"))], mainhand("bow"))],
        ["Weekly"],
    ),
    Quest(
        "Ender Week", "weekly", 4, 7, "Look down, walk slowly, and bring a boat.",
        [objective("Defeat endermen", [kill("enderman", 30)], [nugs(120), item("ender_pearl", 16)])], ["Weekly"],
    ),

    # ---------- The other guild ----------
    Quest(
        "The Rivermoor Regatta", "story", -90, 40, "Twelve boats, one river, and hardly any rules.",
        [objective("Reach the finish", [visit("the finish line", (300, 63, 900), 12)], [nugs(60)], timer(15))],
        created_by=102, guild_id=OTHER_GUILD_ID,
    ),
    Quest(
        "Mill Repairs", "minor", -8, 30, "The wheel turns, but only on Tuesdays.",
        [objective("Bring planks", [mine("oak_log", 48)], [nugs(30)])], created_by=102, guild_id=OTHER_GUILD_ID,
    ),
]


async def store(connection: asyncpg.Connection, guild_id: int, model: QuestIn, rng: random.Random) -> StoredQuest:
    """Saves a quest in the same way as the API does, but with the same target ids after every reset."""
    quest = await QuestRepository.create(guild_id, model, connection)
    objectives = []
    for index, part in enumerate(model.objectives):
        targets = [
            target.model_copy(update={"target_uuid": UUID(int=rng.getrandbits(128), version=4)}) for target in part.targets
        ]
        part = part.model_copy(update={"order_index": index, "targets": targets})
        stored = await ObjectiveRepository.create(quest.quest_id, part, connection)
        for reward in part.rewards:
            await RewardRepository.create(quest.quest_id, stored.objective_id, reward, connection)
        objectives.append(stored)
    return StoredQuest(quest, objectives)


async def load(connection: asyncpg.Connection, now: datetime) -> list[StoredQuest]:
    rng = random.Random("quests")
    # Quests start at four in the afternoon
    today = now.replace(hour=16, minute=0, second=0, microsecond=0)
    stored = []
    for quest in sorted(QUESTS, key=lambda quest: quest.starts):
        start = today + timedelta(days=quest.starts)
        stored.append(await store(connection, quest.guild_id, QuestIn(
            start_time=start, end_time=start + timedelta(days=quest.days), title=quest.title,
            description=quest.description, tags=quest.tags, quest_type=quest.quest_type, created_by=quest.created_by,
            objectives=quest.objectives,
        ), rng))
        if quest.edited:
            await connection.execute(
                "UPDATE quests_v3.quest SET last_edited_at = $1 WHERE quest_id = $2",
                start + timedelta(days=1, hours=3), stored[-1].quest.quest_id,
            )
    return stored
