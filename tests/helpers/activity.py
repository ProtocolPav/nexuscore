"""What players did in the game, at any time."""
from datetime import datetime, timedelta
from typing import Optional

from tests.helpers.api import Guild


def session(guild: Guild, thorny_id: int, start: datetime, seconds: Optional[float] = None) -> None:
    """A player who was online for that long, or still is without `seconds`."""
    times = [("connect", start)]
    if seconds is not None:
        times.append(("disconnect", start + timedelta(seconds=seconds)))
    for kind, time in times:
        guild.api.sql('INSERT INTO events.connections (thorny_id, type, "time", ignored) VALUES ($1, $2, $3, false)',
                      thorny_id, kind, time)


def interact(guild: Guild, thorny_id: int, action: str, reference: str, time: Optional[datetime] = None,
             coordinates: tuple[int, int, int] = (0, 64, 0), dimension: str = "minecraft:overworld",
             mainhand: Optional[str] = None) -> int:
    """Something a player did, now by default. Returns its id."""
    [row] = guild.api.sql("""
        INSERT INTO events.interactions (thorny_id, type, reference, coordinates, dimension, mainhand, "time")
        VALUES ($1, $2, $3, $4, $5, $6, coalesce($7, now())) RETURNING interaction_id
    """, thorny_id, action, reference, list(coordinates), dimension, mainhand, time)
    return row["interaction_id"]
