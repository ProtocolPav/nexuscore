"""The daily quest templates, and the daily quests of the last two months.

Nexuscore creates today's daily quest and the ones after it when it starts.
"""
import random
from datetime import datetime, timedelta
from typing import Any

import asyncpg

from dev_tools.fixtures.guilds import GUILD_ID
from dev_tools.fixtures.players import PAVEL_THORNY_ID
from dev_tools.fixtures.quests import StoredQuest, store
from src.models.quests.daily import DailyTemplateIn
from src.repositories.quests.daily_quest import DailyQuestRepository
from src.repositories.quests.daily_template import DailyTemplateRepository
from src.services.daily_quest import DailyQuestService
from src.settings import settings
from src.utils.daily_generator import generate_daily_quest

DAYS = 60


def _between(low: int, high: int) -> dict[str, int]:
    return {"min": low, "max": high}


def _kill(entity: str, low: int, high: int) -> dict[str, Any]:
    return {"target_type": "kill", "entity": f"minecraft:{entity}", "count": _between(low, high)}


def _mine(block: str, low: int, high: int) -> dict[str, Any]:
    return {"target_type": "mine", "block": f"minecraft:{block}", "count": _between(low, high)}


def _visit(helper_text: str, x: int, y: int, z: int) -> dict[str, Any]:
    return {"target_type": "visit", "helper_text": helper_text, "coordinates": (x, y, z), "horizontal_radius": 25,
            "count": {"choices": [1]}}


def _nugs(low: int, high: int) -> dict[str, Any]:
    return {"balance": _between(low, high)}


def _item(name: str, low: int, high: int) -> dict[str, Any]:
    return {"item": f"minecraft:{name}", "count": _between(low, high)}


TEMPLATES: list[dict[str, Any]] = [
    {
        "name": "Sheep Hunt", "weight": 2, "title": "Daily: Shear Pressure",
        "description": "The weavers are out of wool. Bring down {targets}, and try not to look them in the eye.",
        "objective_description": "Defeat {targets}", "objective_display": "Defeat {count} sheep", "objective_type": "kill",
        "targets": [_kill("sheep", 8, 15)],
        "rewards": [_nugs(15, 30), _item("white_wool", 16, 32)],
    },
    {
        "name": "Ore Rush", "weight": 3, "title": "Daily: Ore Rush",
        "description": "The smith has fires to feed. Mine {targets} before the day is over.",
        "objective_description": "Mine {targets}", "objective_type": "mine", "target_picks": _between(1, 2),
        "targets": [_mine("coal_ore", 20, 40), _mine("iron_ore", 12, 24), _mine("deepslate_redstone_ore", 10, 20),
                    _mine("lapis_ore", 6, 12)],
        "customizations": {"natural_block": {"chance": 1}},
        "rewards": [_nugs(20, 40), _item("iron_ingot", 4, 10), _item("experience_bottle", 8, 16)], "reward_picks": 2,
    },
    {
        "name": "Undead Patrol", "weight": 3, "title": "Daily: Undead Patrol",
        "description": "The town guard has the evening off. Somebody has to deal with {targets}.",
        "objective_description": "Defeat {targets}", "objective_type": "kill", "logic": "or",
        "target_count": {"choices": [20, 25, 30]},
        "targets": [_kill("zombie", 1, 1), _kill("skeleton", 1, 1), _kill("drowned", 1, 1)],
        "customizations": {"mainhand": {"chance": 0.3, "items": ["minecraft:iron_sword", "minecraft:stone_sword"]}},
        "rewards": [_nugs(25, 45)],
    },
    {
        "name": "Lumberjack", "weight": 2, "title": "Daily: Timber!",
        "description": "The sawmill is waiting for {targets}.",
        "objective_description": "Chop {targets}", "objective_type": "mine", "target_picks": {"choices": [1]},
        "targets": [_mine("oak_log", 48, 80), _mine("birch_log", 32, 64), _mine("dark_oak_log", 48, 96)],
        "customizations": {"natural_block": {"chance": 0.5}},
        "rewards": [_nugs(15, 30), _item("apple", 6, 12)],
    },
    {
        "name": "Nether Errand", "title": "Daily: A Warm Errand",
        "description": "It is only {targets}. What could go wrong?",
        "objective_description": "Defeat {targets} in the Nether", "objective_type": "kill", "logic": "sequential",
        "targets": [_kill("magma_cube", 5, 10), _kill("blaze", 4, 8)],
        "customizations": {"maximum_deaths": {"chance": 0.5, "deaths": _between(2, 4)}},
        "rewards": [_nugs(40, 70), _item("blaze_rod", 2, 5)],
    },
    {
        "name": "Sightseeing", "weight": 2, "title": "Daily: Sightseeing",
        "description": "Close the chest, leave the farm and go outside. The view is free today.",
        "objective_description": "Visit the sights", "objective_type": "visit", "target_picks": _between(1, 2),
        "targets": [_visit("Lanternport harbour", 812, 67, -340), _visit("the observatory", -420, 168, -1980),
                    _visit("the Quiet Quarry", -1240, 41, 655), _visit("the Old Keep", 1875, 92, 1420)],
        "rewards": [_nugs(20, 35)],
    },
    {
        "name": "Speed Mining", "title": "Daily: Against the Clock",
        "description": "Mine {targets}, quickly. The clock starts when you do.",
        "objective_description": "Mine {targets} in time", "objective_type": "mine",
        "targets": [_mine("stone", 80, 160)],
        "customizations": {
            "timer": {"chance": 1, "seconds": {"choices": [600, 900]}},
            "location": {"chance": 0.4, "locations": [
                {"coordinates": (-1240, 41, 655), "horizontal_radius": 80, "vertical_radius": 60},
            ]},
        },
        "rewards": [_nugs(30, 50), _item("diamond", 1, 2)],
    },
    {
        "name": "One Life", "title": "Daily: One Life",
        "description": "Defeat {targets} without dying once. No pressure.",
        "objective_description": "Defeat {targets} without dying", "objective_type": "kill",
        "targets": [_kill("creeper", 6, 12), _kill("spider", 6, 12)],
        "customizations": {"maximum_deaths": {"chance": 1, "deaths": {"choices": [0]}}},
        "rewards": [_nugs(50, 80), {
            "item": "minecraft:totem_of_undying", "count": {"choices": [1]}, "display_name": "A Second Life",
            "item_metadata": [{"metadata_type": "lore", "item_lore": ["Just in case."]}],
        }],
    },
    {
        "name": "Button Masher", "enabled": False, "title": "Daily: Do Not Press",
        "description": "There is a button at spawn. Please press it {count} times.",
        "objective_description": "Press the button", "objective_type": "scriptevent",
        "targets": [{"target_type": "scriptevent", "script_id": "quest:button_1", "count": _between(5, 10)}],
        "rewards": [_nugs(5, 10)],
    },
    {
        "name": "Ender Trouble", "enabled": False, "title": "Daily: Ender Trouble",
        "description": "They keep moving the hedge. Defeat {targets}.",
        "objective_description": "Defeat {targets}", "objective_type": "kill",
        "targets": [_kill("enderman", 10, 20)],
        "rewards": [_nugs(40, 60), _item("ender_pearl", 4, 8)],
    },
]


async def load(connection: asyncpg.Connection, now: datetime) -> list[StoredQuest]:
    rng = random.Random("dailies")
    repository = DailyTemplateRepository(connection)
    templates = []
    for index, template in enumerate(TEMPLATES):
        model = DailyTemplateIn(created_by=PAVEL_THORNY_ID if index % 3 == 0 else 1, **template)
        templates.append(await repository.create(GUILD_ID, model))
    await connection.execute(
        "UPDATE quests_v3.daily_template SET created_at = $1", now - timedelta(days=DAYS + 5),
    )

    enabled = [template for template in templates if template.enabled]
    today = now.date()
    previous = None
    stored = []
    for days_ago in range(DAYS, 0, -1):
        day = today - timedelta(days=days_ago)
        template = DailyQuestService._choose_template(enabled, previous, rng)
        previous = template.template_id
        model = generate_daily_quest(template, day, rng, duration_hours=settings.DAILY_QUEST_DURATION_HOURS)
        # An admin gave this one a personal touch
        edited = days_ago == 20
        if edited:
            model = model.model_copy(update={"title": "Daily: The Mayor's Birthday"})
        quest = await store(connection, GUILD_ID, model, rng)
        if edited:
            await connection.execute(
                "UPDATE quests_v3.quest SET last_edited_at = $1 WHERE quest_id = $2",
                model.start_time - timedelta(days=2), quest.quest.quest_id,
            )
        await DailyQuestRepository.create(GUILD_ID, day, quest.quest.quest_id, template.template_id, connection)
        stored.append(quest)
    return stored
