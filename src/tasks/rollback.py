import asyncio
import logging

from src.dependencies.database import db
from src.dependencies.services import build_rollback_service
from src.services.rollback import RollbackService
from src.settings import settings
from src.utils.rollback_queue import rollback_queue

logger = logging.getLogger(__name__)


async def _worker(service: RollbackService) -> None:
    while True:
        key = await rollback_queue.get()
        try:
            await service.compute_player(key)
        except asyncio.CancelledError:
            raise
        except Exception:
            # compute_player stores its own failures, this is only if that failed too
            logger.exception("Rollback worker failed on %s", key)
        finally:
            rollback_queue.done(key)


async def rollback_workers() -> None:
    """
    Computes queued player Rollbacks in the background, `ROLLBACK_WORKERS` at a time.

    Requests never compute a Rollback themselves: they queue it and return its status,
    so the website can show progress while it is computed here. On startup, Rollbacks
    left queued or computing by a restart are queued again.
    """
    service = build_rollback_service(db)

    try:
        requeued = await service.requeue_unfinished()
        if requeued:
            logger.info("Re-queued %d unfinished Rollbacks", requeued)
    except Exception:
        logger.exception("Could not re-queue unfinished Rollbacks")

    await asyncio.gather(*(_worker(service) for _ in range(settings.ROLLBACK_WORKERS)))
