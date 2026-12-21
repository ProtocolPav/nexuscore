from typing import Annotated

from pydantic import PlainSerializer, WithJsonSchema

DISCORD_ID_PATTERN = r"^[0-9]+$"


def _serialize_discord_id(value: int) -> str:
    return str(value)


DiscordID = Annotated[
    int,
    PlainSerializer(_serialize_discord_id, return_type=str, when_used="json"),
    WithJsonSchema({"anyOf": [{"type": "integer"}, {"type": "string", "pattern": DISCORD_ID_PATTERN}]},
                   mode="validation"),
    WithJsonSchema({"type": "string", "pattern": DISCORD_ID_PATTERN}, mode="serialization"),
]
"""
A Discord snowflake ID (guild, user, channel, thread, ...).

Snowflakes are larger than 2^53, so JavaScript rounds them when it parses them as
JSON numbers. They are returned as strings in JSON, and accepted as either an int
or a string of digits. In Python (and in `model_dump()`, so in SQL parameters) they
stay `int`.
"""
