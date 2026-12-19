import asyncio
import logging

from src.dependencies.database import db
from src.dependencies.services import build_rollback_service
from src.services.rollback import RollbackService
from src.settings import settings
from src.utils.rollback_queue import rollback_queue

logger = logging.getLogger(__name__)

# How often baselines are checked for being missing or stale
BASELINE_CHECK_SECONDS = 300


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
    left queued or computing by a restart are queued again, and the guild baselines are
    computed before any player; after that they are checked every BASELINE_CHECK_SECONDS.
    """
    service = build_rollback_service(db)

    try:
        requeued = await service.requeue_unfinished()
        if requeued:
            logger.info("Re-queued %d unfinished Rollbacks", requeued)
    except Exception:
        logger.exception("Could not re-queue unfinished Rollbacks")

    # Baselines first, every player Rollback is ranked against one
    await _warm_baselines(service)

    await asyncio.gather(
        _baseline_loop(service),
        *(_worker(service) for _ in range(settings.ROLLBACK_WORKERS)),
    )


async def _warm_baselines(service: RollbackService) -> None:
    try:
        await service.warm_baselines()
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.exception("Could not warm Rollback baselines")


async def _baseline_loop(service: RollbackService) -> None:
    """Keeps baselines fresh, e.g. recomputes them once the cut-off moves at UTC midnight"""
    while True:
        await asyncio.sleep(BASELINE_CHECK_SECONDS)
        await _warm_baselines(service)
