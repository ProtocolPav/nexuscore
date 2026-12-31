"""Daily templates for the tests."""
from tests.helpers.api import Guild, ok
from tests.helpers.quests import QUESTS, kill

DAILY = f"{QUESTS}/daily"
TEMPLATES = f"{DAILY}/templates"


def between(low: int, high: int) -> dict:
    return {"min": low, "max": high}


def one_of(*choices: int) -> dict:
    return {"choices": list(choices)}


def template_body(created_by: int, **fields) -> dict:
    return {
        "name": "Sheep Hunt",
        "created_by": created_by,
        "title": "Daily: Shear Pressure",
        "description": "Kill {targets}!",
        "objective_description": "Kill {targets}",
        "objective_type": "kill",
        "targets": [kill("sheep", one_of(5))],
        "rewards": [{"balance": one_of(10)}],
        **fields,
    }


def new_template(guild: Guild, **fields) -> dict:
    return ok(guild.post(TEMPLATES, template_body(guild.owner, **fields)), 201)
