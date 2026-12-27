"""Projects for the tests."""
from tests.helpers.api import Guild, ok

PROJECTS = "/guilds/me/projects"


def project_body(guild: Guild, name: str = "Spawn Village", **fields) -> dict:
    return {"owner_id": guild.owner, "name": name, "description": "A village", "coordinates": [100, 64, -200],
            "dimension": "minecraft:overworld", "pin_id": None, **fields}


def new_project(guild: Guild, name: str = "Spawn Village", **fields) -> dict:
    return ok(guild.post(PROJECTS, project_body(guild, name, **fields)), 201)
