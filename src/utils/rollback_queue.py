import asyncio
from collections import deque
from typing import Optional

# guild_id, thorny_id, year
RollbackKey = tuple[int, int, int]


class RollbackQueue:
    """
    In-process FIFO of Rollbacks waiting to be computed. A Rollback is only ever in the
    queue once, whether it is waiting or being computed, so asking twice does not
    compute it twice.
    """

    def __init__(self):
        self._queue: asyncio.Queue[RollbackKey] = asyncio.Queue()
        self._waiting: deque[RollbackKey] = deque()
        self._computing: set[RollbackKey] = set()

    def put(self, key: RollbackKey) -> bool:
        """Adds the Rollback to the back of the queue. False if it is already queued or computing"""
        if key in self._computing or key in self._waiting:
            return False

        self._waiting.append(key)
        self._queue.put_nowait(key)
        return True

    async def get(self) -> RollbackKey:
        """Waits for the next Rollback, and marks it as computing. Call `done` when finished"""
        key = await self._queue.get()
        self._waiting.remove(key)
        self._computing.add(key)
        return key

    def done(self, key: RollbackKey) -> None:
        self._computing.discard(key)
        self._queue.task_done()

    def contains(self, key: RollbackKey) -> bool:
        return key in self._computing or key in self._waiting

    def position(self, key: RollbackKey) -> Optional[int]:
        """1 for the next Rollback to be computed, 0 while computing, None if not in the queue"""
        if key in self._computing:
            return 0

        try:
            return self._waiting.index(key) + 1
        except ValueError:
            return None


rollback_queue = RollbackQueue()
