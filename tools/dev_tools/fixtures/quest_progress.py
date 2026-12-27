"""Who did which quests, at times when they were really playing."""
import json
import random
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Literal, Optional

import asyncpg

from dev_tools.fixtures.activity import Session
from dev_tools.fixtures.insert import insert
from dev_tools.fixtures.players import PAVEL, PLAYERS, Kind, Player
from dev_tools.fixtures.quests import StoredQuest
from src.models.quests.daily import DAILY_QUEST_TYPE
from src.models.quests.objective import ObjectiveDB
from src.models.quests.objective_customization.progress import CustomizationProgress, DeathCustomizationProgress
from src.models.quests.objective_targets.progress import TARGET_TYPE_MAP

# What the player is going to do. `accepted` is an active quest that they haven't started yet
Plan = Literal["completed", "failed", "abandoned", "active", "accepted"]

# So that Pavel always has one of each
PAVEL_PLANS: dict[str, Plan] = {
    "The Lantern Road": "completed",
    "Bees in the Belfry": "completed",
    "The Drowned Bell": "completed",
    "The Miller's Debt": "abandoned",
    "Salt and Iron": "completed",
    "Ghosts of the Quarry": "failed",
    "Ashes of the Old Keep": "completed",
    "The Hollow Crown": "active",
}

# The chance to take on a quest, and a daily quest on a day that they play
_ACCEPTS: dict[Kind, tuple[float, float]] = {
    "regular": (0.75, 0.6), "occasional": (0.5, 0.35), "newcomer": (0.8, 0.7), "left": (0.6, 0.3), "never_played": (0, 0),
}


@dataclass
class Progress:
    thorny_id: int
    quest_id: int
    accept_time: datetime
    status: str = "active"
    end_time: Optional[datetime] = None
    objectives: list[dict[str, Any]] = field(default_factory=list)


class _Clock:
    """Passes time while the player is online."""

    def __init__(self, sessions: list[Session], start: datetime):
        self.sessions = [session for session in sessions if session.end > start]
        self.now = max(start, self.sessions[0].start) if self.sessions else start

    def play(self, seconds: float, at_once: bool = False) -> bool:
        """Goes forward by that much playtime. False when the player didn't play for that long."""
        while self.sessions:
            session = self.sessions[0]
            self.now = max(self.now, session.start)
            left = (session.end - self.now).total_seconds()
            if seconds <= left:
                self.now += timedelta(seconds=seconds)
                return True
            if not at_once:
                seconds -= left
            self.sessions.pop(0)
        return False


def _can_fail(objective: ObjectiveDB) -> bool:
    timer, deaths = objective.customizations.timer, objective.customizations.maximum_deaths
    return bool(timer and timer.fail or deaths and deaths.fail)


def _counts(objective: ObjectiveDB, share: float, rng: random.Random) -> list[int]:
    """How far the player is with each target, from 0 to 1 of the whole objective."""
    if objective.logic == "or":
        total = int(objective.target_count * share)
        counts = [0] * len(objective.targets)
        for _ in range(total):
            counts[rng.randrange(len(counts))] += 1
        return counts
    if objective.logic == "sequential":
        done = share * len(objective.targets)
        return [int(target.count * max(0.0, min(1.0, done - index))) for index, target in enumerate(objective.targets)]
    return [int(target.count * share) for target in objective.targets]


def _objective(objective: ObjectiveDB, status: str, start: Optional[datetime], end: Optional[datetime], share: float,
               died_too_often: bool, rng: random.Random) -> dict[str, Any]:
    targets = []
    for target, count in zip(objective.targets, _counts(objective, share, rng)):
        progress = {"target_uuid": target.target_uuid, "target_type": target.target_type, "count": count}
        if target.target_type == "visit":
            progress["seconds"] = int(target.seconds * share)
        targets.append(TARGET_TYPE_MAP[target.target_type](**progress).model_dump(mode="json"))

    customizations = CustomizationProgress()
    limit = objective.customizations.maximum_deaths
    if limit:
        deaths = limit.deaths + 1 if died_too_often else rng.randint(0, limit.deaths) if start else 0
        customizations = CustomizationProgress(maximum_deaths=DeathCustomizationProgress(deaths=deaths))

    return {
        "objective_id": objective.objective_id, "status": status, "start_time": start, "end_time": end,
        "target_progress": json.dumps(targets), "customization_progress": customizations.model_dump_json(),
    }


def play(stored: StoredQuest, thorny_id: int, plan: Plan, clock: _Clock, now: datetime, rng: random.Random) -> Progress:
    """Plays the quest as planned, as long as the player is online for long enough before it ends."""
    quest, objectives = stored.quest, stored.objectives
    progress = Progress(thorny_id, quest.quest_id, clock.now)
    deadline = min(quest.end_time, now)
    # The objective at which it goes wrong or stops, if it does
    stop = None
    if plan == "failed":
        stop = rng.choice([index for index, objective in enumerate(objectives) if _can_fail(objective)])
    elif plan in ("abandoned", "active"):
        stop = len(objectives) // 2
    elif plan == "accepted":
        stop = 0

    clock.play(rng.randint(60, 600))
    running = plan != "accepted"
    for index, objective in enumerate(objectives):
        if not running:
            progress.objectives.append(_objective(objective, "pending", None, None, 0, False, rng))
            continue

        timer = objective.customizations.timer
        seconds = min(rng.lognormvariate(6.6, 0.6), 5400)
        if timer and timer.fail:
            seconds = min(seconds, timer.seconds * 0.9)
        start = clock.now
        stops = index == stop
        by_time = stops and plan == "failed" and timer and timer.fail
        if by_time:
            seconds = timer.seconds
        finished = clock.play(seconds, at_once=bool(timer))
        if timer and finished:
            # It only starts when there is enough time for it
            start = clock.now - timedelta(seconds=seconds)
        end = clock.now

        if not finished or end > deadline or stops and plan == "active":
            # They are still busy with it, unless the quest ended first
            running = False
            over = quest.end_time <= now
            progress.status = "abandoned" if over else "active"
            progress.end_time = quest.end_time if over else None
            began = start <= deadline
            progress.objectives.append(_objective(
                objective, progress.status if began else "pending", start if began else None,
                progress.end_time if began else None, rng.uniform(0.1, 0.9) if began else 0, False, rng,
            ))
        elif stops:
            running = False
            progress.status, progress.end_time = plan, end
            too_often = plan == "failed" and not by_time
            progress.objectives.append(_objective(objective, plan, start, end, rng.uniform(0.1, 0.9), too_often, rng))
        else:
            progress.objectives.append(_objective(objective, "completed", start, end, 1, False, rng))

    if running:
        progress.status, progress.end_time = "completed", clock.now
    return progress


def _plan(stored: StoredQuest, now: datetime, rng: random.Random) -> Plan:
    plans: dict[Plan, int] = {"completed": 70, "abandoned": 12}
    if any(_can_fail(objective) for objective in stored.objectives):
        plans["failed"] = 14
    if stored.quest.end_time > now:
        plans |= {"active": 50, "accepted": 10}
    return rng.choices(list(plans), list(plans.values()))[0]


def _quests_of(player: Player, quests: list[StoredQuest], sessions: list[Session], now: datetime) -> Iterable[Progress]:
    """The normal quests of a player, who does one at a time."""
    free_from = sessions[0].start
    # The ones that are still running come last, because one of them can be active now. Everyone picks another one first
    ended = [stored for stored in quests if stored.quest.end_time <= now]
    running = [stored for stored in quests if stored.quest.start_time <= now < stored.quest.end_time]
    random.Random(f"order {player.thorny_id}").shuffle(running)
    for stored in ended + running:
        quest = stored.quest
        rng = random.Random(f"progress {player.thorny_id} {quest.title}")
        if player is PAVEL:
            plan = PAVEL_PLANS.get(quest.title)
        else:
            plan = _plan(stored, now, rng) if rng.random() < _ACCEPTS[player.kind][0] else None
        if plan is None:
            continue

        first = max(quest.start_time, free_from)
        options = [session for session in sessions if session.start >= first and session.end <= quest.end_time]
        if not options:
            continue
        # Early on, so there is time to finish it. Quests that are still active were started not long ago
        options = options[-6:] if plan in ("active", "accepted") else options[:max(1, len(options) // 2)]
        session = options[0] if player is PAVEL else rng.choice(options)
        progress = play(stored, player.thorny_id, plan, _Clock(sessions, session.start), now, rng)
        yield progress
        if progress.end_time is None:
            return
        free_from = progress.end_time

        # Some don't give up after failing
        if progress.status == "failed" and player is not PAVEL and rng.random() < 0.4:
            clock = _Clock(sessions, free_from + timedelta(minutes=5))
            if clock.sessions and clock.now < min(quest.end_time, now):
                again = play(stored, player.thorny_id, "completed", clock, now, rng)
                yield again
                if again.end_time is None:
                    return
                free_from = again.end_time


def _dailies_of(player: Player, dailies: list[StoredQuest], sessions: list[Session], now: datetime) -> Iterable[Progress]:
    """The daily quests of a player, each at most once."""
    free_from = sessions[0].start
    for stored in dailies:
        quest = stored.quest
        rng = random.Random(f"daily {player.thorny_id} {(now.date() - quest.start_time.date()).days}")
        # They take the daily quest of the day itself, not the one of the day before
        day_ends = quest.start_time + timedelta(days=1)
        options = [session for session in sessions if max(quest.start_time, free_from) <= session.start < day_ends]
        if not options or rng.random() > _ACCEPTS[player.kind][1]:
            continue
        plan = _plan(stored, now, rng)
        progress = play(stored, player.thorny_id, plan, _Clock(sessions, options[0].start), now, rng)
        yield progress
        if progress.end_time is None:
            return
        free_from = progress.end_time


def simulate(quests: list[StoredQuest], sessions: dict[int, list[Session]], now: datetime) -> list[Progress]:
    everything = []
    for player in PLAYERS:
        played = sessions.get(player.thorny_id)
        if not played:
            continue
        own = [stored for stored in quests if stored.quest.guild_id == player.guild_id]
        everything += _quests_of(
            player, [stored for stored in own if stored.quest.quest_type != DAILY_QUEST_TYPE], played, now,
        )
        everything += _dailies_of(
            player, [stored for stored in own if stored.quest.quest_type == DAILY_QUEST_TYPE], played, now,
        )
    return sorted(everything, key=lambda progress: progress.accept_time)


async def load(connection: asyncpg.Connection, quests: list[StoredQuest], sessions: dict[int, list[Session]],
               now: datetime) -> None:
    everything = list(enumerate(simulate(quests, sessions, now), start=1))
    await insert(connection, "quests_v3.quest_progress", [
        {
            "progress_id": progress_id, "thorny_id": progress.thorny_id, "quest_id": progress.quest_id,
            "accept_time": progress.accept_time, "end_time": progress.end_time, "status": progress.status,
        }
        for progress_id, progress in everything
    ])
    await insert(connection, "quests_v3.objective_progress", [
        {"progress_id": progress_id, **objective}
        for progress_id, progress in everything for objective in progress.objectives
    ])
    await connection.execute("""
        SELECT setval(pg_get_serial_sequence('quests_v3.quest_progress', 'progress_id'), max(progress_id))
        FROM quests_v3.quest_progress
    """)
