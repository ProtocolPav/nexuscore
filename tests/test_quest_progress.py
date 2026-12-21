import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from src.models.quests.objective_progress import ObjectiveProgressDB
from src.models.quests.quest_progress import QuestProgressDB, QuestProgressIn
from src.services.quest_progress import QuestProgressService, quest_start_time


NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)


def objective(objective_id: int, status: str = 'pending', start_time: datetime | None = None) -> ObjectiveProgressDB:
    return ObjectiveProgressDB(
        progress_id=1,
        objective_id=objective_id,
        start_time=start_time,
        end_time=None,
        status=status,
        target_progress=[],
        customization_progress={},
    )


def test_quest_start_time_is_none_before_any_objective_starts():
    assert quest_start_time([]) is None
    assert quest_start_time([objective(1), objective(2)]) is None


def test_quest_start_time_is_the_first_objective_start():
    first = NOW - timedelta(hours=2)
    second = NOW - timedelta(hours=1)

    objectives = [objective(1, 'completed', first), objective(2, 'active', second), objective(3)]

    assert quest_start_time(objectives) == first


class FakeDatabase:
    @asynccontextmanager
    async def get_transaction(self):
        yield None


class FakeQuestRepository:
    def __init__(self):
        self.db = FakeDatabase()

    async def fetch(self, quest_id: int, guild_id: int):
        return SimpleNamespace(
            quest_id=quest_id,
            quest_type='side',
            start_time=NOW - timedelta(days=1),
            end_time=NOW + timedelta(days=30),
        )


class FakeObjectiveRepository:
    async def fetch_all(self, quest_id: int):
        no_customizations = SimpleNamespace(model_dump=lambda: {})
        return [
            SimpleNamespace(objective_id=objective_id, targets=[], customizations=no_customizations)
            for objective_id in (10, 11, 12)
        ]


class FakeQuestProgressRepository:
    def __init__(self):
        self.updates = []

    async def create(self, model: QuestProgressIn, conn) -> QuestProgressDB:
        return QuestProgressDB(
            progress_id=1,
            thorny_id=model.thorny_id,
            quest_id=model.quest_id,
            accept_time=NOW,
            end_time=None,
            status='active',
        )

    async def update(self, progress_id, model, conn):
        self.updates.append(model)


class FakeObjectiveProgressRepository:
    def __init__(self):
        self.created: list[ObjectiveProgressDB] = []

    async def create(self, progress_id: int, objective_id: int, model, conn):
        self.created.append(objective(objective_id))

    async def fetch_all(self, progress_id: int) -> list[ObjectiveProgressDB]:
        return self.created


def test_accepting_leaves_every_objective_pending():
    quest_progress_repo = FakeQuestProgressRepository()
    objective_progress_repo = FakeObjectiveProgressRepository()
    service = QuestProgressService(
        FakeQuestRepository(), FakeObjectiveRepository(), quest_progress_repo, objective_progress_repo
    )

    progress = asyncio.run(service.new(guild_id=1, model=QuestProgressIn(thorny_id=34, quest_id=453)))

    assert progress.status == 'active'
    assert progress.accept_time == NOW
    assert progress.start_time is None
    assert [o.objective_id for o in progress.objectives] == [10, 11, 12]
    assert all(o.status == 'pending' and o.start_time is None for o in progress.objectives)
    assert quest_progress_repo.updates == []
