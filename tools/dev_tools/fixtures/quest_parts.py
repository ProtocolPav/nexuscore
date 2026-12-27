"""Short names for the parts of a quest, so the quests themselves stay readable."""
from collections.abc import Iterable
from typing import Any, Optional

from src.models.quests.objective import ObjectiveIn
from src.models.quests.objective_customization.customization import (
    Customizations,
    LocationCustomization,
    MainhandCustomization,
    MaximumDeathsCustomization,
    NaturalBlockCustomization,
    TimerCustomization,
    Waypoint,
    WaypointCustomization,
)
from src.models.quests.objective_targets.target import (
    KillTargetModel,
    MineTargetModel,
    ScriptEventTargetModel,
    VisitTargetModel,
)
from src.models.quests.reward import RewardIn

Coordinates = tuple[int, int, int]


# ---------- Targets ----------

def kill(entity: str, count: int) -> KillTargetModel:
    return KillTargetModel(target_type="kill", entity=f"minecraft:{entity}", count=count)


def mine(block: str, count: int) -> MineTargetModel:
    return MineTargetModel(target_type="mine", block=f"minecraft:{block}", count=count)


def event(script_id: str, count: int = 1) -> ScriptEventTargetModel:
    return ScriptEventTargetModel(target_type="scriptevent", script_id=f"quest:{script_id}", count=count)


def visit(helper_text: str, coordinates: Coordinates, radius: int = 15, height: Optional[int] = None,
          seconds: int = 2) -> VisitTargetModel:
    return VisitTargetModel(
        target_type="visit", helper_text=helper_text, coordinates=coordinates, horizontal_radius=radius,
        vertical_radius=height, seconds=seconds, count=1,
    )


# ---------- Customizations ----------

def mainhand(item: str) -> dict[str, Any]:
    return {"mainhand": MainhandCustomization(item=f"minecraft:{item}")}


def location(coordinates: Coordinates, radius: int = 30, height: int = 20) -> dict[str, Any]:
    return {"location": LocationCustomization(
        coordinates=coordinates, horizontal_radius=radius, vertical_radius=height,
    )}


def timer(minutes: int, fail: bool = True) -> dict[str, Any]:
    return {"timer": TimerCustomization(seconds=minutes * 60, fail=fail)}


def deaths(count: int, fail: bool = True) -> dict[str, Any]:
    return {"maximum_deaths": MaximumDeathsCustomization(deaths=count, fail=fail)}


def natural() -> dict[str, Any]:
    """Blocks placed by players don't count."""
    return {"natural_block": NaturalBlockCustomization()}


def waypoints(*places: Coordinates, kind: str = "star", dimension: str = "overworld") -> dict[str, Any]:
    return {"waypoint": WaypointCustomization(waypoints=[
        Waypoint(coordinates=place, waypoint_type=kind, dimension=f"minecraft:{dimension}") for place in places
    ])}


# ---------- Rewards ----------

def nugs(balance: int) -> RewardIn:
    return RewardIn(balance=balance, item=None, count=None, display_name=None, item_metadata=[])


def item(name: str, count: int = 1, display: Optional[str] = None, *metadata: dict[str, Any]) -> RewardIn:
    return RewardIn(
        balance=None, item=f"minecraft:{name}", count=count, display_name=display, item_metadata=list(metadata),
    )


def enchanted(enchantment: str, level: int) -> dict[str, Any]:
    return {"metadata_type": "enchantment", "enchantment_id": f"minecraft:{enchantment}", "enchantment_level": level}


def random_enchantments(level_min: int, level_max: int, treasure: bool = False) -> dict[str, Any]:
    return {"metadata_type": "enchantment_random", "level_min": level_min, "level_max": level_max,
            "treasure": treasure}


def potion(effect: str, delivery: str = "Consume") -> dict[str, Any]:
    return {"metadata_type": "potion", "potion_effect": f"minecraft:{effect}", "potion_delivery": delivery}


def named(name: str) -> dict[str, Any]:
    return {"metadata_type": "name", "item_name": name}


def lore(*lines: str) -> dict[str, Any]:
    return {"metadata_type": "lore", "item_lore": list(lines)}


def damaged(percentage: float) -> dict[str, Any]:
    return {"metadata_type": "damage", "damage_percentage": percentage}


# ---------- Objective ----------

def objective(description: str, targets: Iterable[Any], rewards: Iterable[RewardIn] = (), *customizations: dict[str, Any],
              logic: str = "and", any_of: Optional[int] = None, display: Optional[str] = None) -> ObjectiveIn:
    """With `any_of`, that many of all the targets together are enough. Its place in the quest is set later."""
    targets = list(targets)
    return ObjectiveIn(
        description=description, display=display, order_index=0, objective_type=targets[0].target_type,
        logic="or" if any_of else logic, target_count=any_of, targets=targets, rewards=list(rewards),
        customizations=Customizations(**{key: value for part in customizations for key, value in part.items()}),
    )
