"""Quests for the tests, and what players do with them."""
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import httpx

from tests.helpers.api import Guild, ok

QUESTS = "/guilds/me/quests"
PROGRESS = f"{QUESTS}/progress"

NOTHING = {"balance": None, "item": None, "count": None, "display_name": None, "item_metadata": []}


def from_now(**time) -> str:
    """The time this long from now, or ago when it is negative."""
    return (datetime.now(timezone.utc) + timedelta(**time)).isoformat()


# ---------- What is sent to create a quest ----------

def kill(entity: str = "zombie", count: int = 10, **fields) -> dict:
    return {"target_type": "kill", "entity": f"minecraft:{entity}", "count": count, **fields}


def mine(block: str = "stone", count: int = 10, **fields) -> dict:
    return {"target_type": "mine", "block": f"minecraft:{block}", "count": count, **fields}


def script_event(script_id: str = "everthorn:bell", count: int = 1, **fields) -> dict:
    return {"target_type": "scriptevent", "script_id": script_id, "count": count, **fields}


def visit(**fields) -> dict:
    return {
        "target_type": "visit", "helper_text": "the harbour", "coordinates": [10, 64, -20],
        "horizontal_radius": 5, "vertical_radius": 3, "seconds": 4, "count": 1, **fields,
    }


def nugs(balance: int = 10) -> dict:
    return {**NOTHING, "balance": balance}


def item(name: str = "diamond", count: int = 1, **fields) -> dict:
    return {**NOTHING, "item": f"minecraft:{name}", "count": count, **fields}


def objective(*targets: dict, order: int = 0, **fields) -> dict:
    targets = targets or (kill(),)
    return {
        "description": f"Objective {order}",
        "order_index": order,
        "objective_type": targets[0]["target_type"],
        "logic": "and",
        "targets": list(targets),
        "customizations": {},
        "rewards": [],
        **fields,
    }


def quest_body(guild: Guild, *objectives: dict, **fields) -> dict:
    return {
        "start_time": from_now(days=-1),
        "end_time": from_now(days=7),
        "title": "Test quest",
        "description": "A quest",
        "tags": ["test"],
        "quest_type": "side",
        "created_by": guild.owner,
        "objectives": list(objectives) or [objective()],
        **fields,
    }


# ---------- What admins do ----------

def new_quest(guild: Guild, *objectives: dict, **fields) -> dict:
    return ok(guild.post(QUESTS, quest_body(guild, *objectives, **fields)), 201)


def edit(guild: Guild, quest: dict, *objectives: dict, **fields) -> httpx.Response:
    return guild.patch(f"{QUESTS}/{quest['quest_id']}", {"objectives": list(objectives), **fields})


def ended_quest(guild: Guild, *objectives: dict, start_time: str, end_time: str, **fields) -> dict:
    """A quest that is over already. A new quest can't be, so it is created running and then moved back."""
    quest = new_quest(guild, *objectives, start_time=start_time, **fields)
    return ok(edit(guild, quest, end_time=end_time))


def end(guild: Guild, quest: dict) -> None:
    """Lets a quest end a minute ago, as if time had passed."""
    guild.api.sql(
        "UPDATE quests_v3.quest SET end_time = now() - interval '1 minute' WHERE quest_id = $1", quest["quest_id"]
    )


# ---------- What players and the game do ----------

def accept(guild: Guild, thorny_id: int, quest: dict) -> dict:
    return ok(guild.post(PROGRESS, {"thorny_id": thorny_id, "quest_id": quest["quest_id"]}), 201)


def save(guild: Guild, progress: dict, *objectives: dict, **fields) -> httpx.Response:
    """What the game sends when something about a player's progress changes."""
    return guild.request("PUT", f"{PROGRESS}/{progress['progress_id']}", json={"objectives": list(objectives), **fields})


def start(guild: Guild, progress: dict, index: int = 0) -> dict:
    return ok(save(guild, progress, {
        "objective_id": progress["objectives"][index]["objective_id"], "status": "active", "start_time": from_now(),
    }))


def counted(progress: dict, *counts: int, index: int = 0) -> dict:
    """An objective with this many of each target done."""
    objective_progress = progress["objectives"][index]
    return {
        "objective_id": objective_progress["objective_id"],
        "target_progress": [
            {**target, "count": count} for target, count in zip(objective_progress["target_progress"], counts, strict=True)
        ],
    }


def reached(guild: Guild, progress: dict) -> list[dict]:
    """Every objective with all of its targets done, without changing its status."""
    quest = ok(guild.get(f"{QUESTS}/{progress['quest_id']}"))
    return [
        counted(progress, *[target["count"] for target in o["targets"]], index=index)
        for index, o in enumerate(quest["objectives"])
    ]


def finish(guild: Guild, progress: dict, status: str = "completed") -> dict:
    """Ends a quest with every objective in the same state."""
    counts = reached(guild, progress) if status == "completed" else [{}] * len(progress["objectives"])
    return ok(save(guild, progress, *[
        {**count, "objective_id": o["objective_id"], "status": status,
         "start_time": o["start_time"] or from_now(minutes=-5), "end_time": from_now()}
        for o, count in zip(progress["objectives"], counts, strict=True)
    ], status=status, end_time=from_now()))


def active(guild: Guild, thorny_id: int, quest_type: Optional[str] = None) -> Any:
    """The quest a player is on, or None."""
    response = guild.get(f"{PROGRESS}/user/{thorny_id}/active", **({"quest_type": quest_type} if quest_type else {}))
    return None if response.status_code == 404 else ok(response)


def all_progress(guild: Guild, thorny_id: int) -> list[dict]:
    return ok(guild.get(f"{PROGRESS}/user/{thorny_id}"))


def statuses(progress: dict) -> list[str]:
    return [o["status"] for o in progress["objectives"]]
