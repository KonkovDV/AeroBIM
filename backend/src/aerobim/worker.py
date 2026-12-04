"""Dedicated package-analysis worker; the API never executes queued IFC analysis.

Each reserved job runs in a fresh child process (``spawn``): a crash, a leak or
a native fault inside IFC parsing ends that child, not the worker. The child's
lease heartbeat dies with it, so lease recovery retries the job, or moves it to
``DEAD_LETTER`` once the retry budget is spent, the same way as after a worker
crash. ``AEROBIM_WORKER_ISOLATION=inline`` runs jobs in the worker process.
"""

from __future__ import annotations

import multiprocessing
import os
import signal
import time
from collections.abc import Callable
from typing import Any

from aerobim.core.di.tokens import Tokens
from aerobim.domain.models import JobStatus
from aerobim.infrastructure.adapters.redis_analyze_job_queue import (
    AnalyzeQueuePayloadError,
    QueueReservation,
    RedisAnalyzeJobQueue,
)
from aerobim.infrastructure.di.bootstrap import bootstrap_container

_TERMINAL = {
    JobStatus.SUCCEEDED,
    JobStatus.FAILED,
    JobStatus.CANCELLED,
    JobStatus.DEAD_LETTER,
}
# Exit code reported for a child stopped at the job time limit (as timeout(1)).
TIMEOUT_EXIT_CODE = 124

JobExecutor = Callable[[QueueReservation], int]


def _child_main(job_id: str, payload: str) -> None:
    container = bootstrap_container()
    runner = container.resolve(Tokens.ANALYZE_PROJECT_PACKAGE_JOB_RUNNER)
    runner.run(job_id, RedisAnalyzeJobQueue.decode_request(payload))


def run_job_in_child(
    job_id: str,
    payload: str,
    *,
    timeout_seconds: float | None = None,
    target: Callable[[str, str], None] = _child_main,
) -> int:
    """Run one job in a fresh interpreter and return its exit code.

    A child still running at ``timeout_seconds`` is terminated, then killed;
    the job keeps its unrenewed lease, and lease recovery takes it from there.
    """

    process = multiprocessing.get_context("spawn").Process(
        target=target,
        args=(job_id, payload),
        name=f"aerobim-analyze-{job_id}",
    )
    process.start()
    process.join(timeout_seconds if timeout_seconds and timeout_seconds > 0 else None)
    if process.is_alive():
        process.terminate()
        process.join(10)
        if process.is_alive():
            process.kill()
            process.join()
        return TIMEOUT_EXIT_CODE
    return int(process.exitcode or 0)


def recover(queue: Any, store: Any, *, min_idle_ms: int) -> None:
    """Settle deliveries that stayed pending, using the job store's lease state."""

    store.reclaim_stale_running()
    store.requeue_abandoned_failures()
    queue.migrate_legacy_lists()
    for entry in queue.recover_processing(min_idle_ms=min_idle_ms):
        job = store.get(entry.job_id)
        if job is None or job.status in _TERMINAL:
            queue.ack(entry.job_id, entry.entry_id)
        elif job.status is JobStatus.QUEUED:
            queue.retry(entry.job_id, entry.entry_id)
        # RUNNING stays pending: the lease holder acknowledges it, or the lease
        # expires and a later pass retries it.


def process_next(
    queue: Any,
    store: Any,
    execute: JobExecutor,
    logger: Any,
    *,
    timeout_seconds: int = 2,
) -> bool:
    """Reserve and run one delivery. False when nothing was reserved."""

    try:
        reserved = queue.reserve(timeout_seconds=timeout_seconds)
    except AnalyzeQueuePayloadError as exc:
        failed = store.mark_failed(exc.job_id, "durable_queue_payload_invalid")
        if failed is None or failed.status in _TERMINAL:
            queue.ack(exc.job_id, exc.entry_id)
        logger.error("analyze queue payload rejected", job_id=exc.job_id, detail=str(exc))
        return True
    if reserved is None:
        return False
    exit_code = execute(reserved)
    if exit_code != 0:
        logger.error(
            "analyze job process ended abnormally",
            job_id=reserved.job_id,
            exit_code=exit_code,
        )
    job = store.get(reserved.job_id)
    if job is None or job.status in _TERMINAL:
        queue.ack(reserved.job_id, reserved.entry_id)
    # RUNNING/QUEUED remains unacked. Lease recovery will retry it after a
    # child or worker crash; fencing in the job store rejects duplicate commits.
    return True


def _executor(runner: Any) -> JobExecutor:
    if os.getenv("AEROBIM_WORKER_ISOLATION", "process").strip().lower() == "inline":

        def inline(reserved: QueueReservation) -> int:
            runner.run(reserved.job_id, reserved.request)
            return 0

        return inline
    timeout = float(os.getenv("AEROBIM_WORKER_JOB_TIMEOUT_SECONDS", "0") or 0)

    def isolated(reserved: QueueReservation) -> int:
        return run_job_in_child(reserved.job_id, reserved.payload, timeout_seconds=timeout)

    return isolated


def main() -> None:
    container = bootstrap_container()
    settings = container.resolve(Tokens.SETTINGS)
    if not settings.redis_url:
        raise SystemExit("AEROBIM_REDIS_URL is required for the analyze worker")
    queue = RedisAnalyzeJobQueue(settings.redis_url)
    queue.ensure_group()
    store = container.resolve(Tokens.ANALYZE_PROJECT_PACKAGE_JOB_STORE)
    runner = container.resolve(Tokens.ANALYZE_PROJECT_PACKAGE_JOB_RUNNER)
    logger = container.resolve(Tokens.LOGGER)
    execute = _executor(runner)
    stopping = False

    def stop(_signum: int, _frame: object) -> None:
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    recover_every = max(int(os.getenv("AEROBIM_WORKER_RECOVERY_SECONDS", "15")), 1)
    last_recovery = 0.0
    logger.info("dedicated analyze worker started", consumer=queue.consumer)
    while not stopping:
        now = time.monotonic()
        if now - last_recovery >= recover_every:
            recover(queue, store, min_idle_ms=recover_every * 1000)
            last_recovery = now
        process_next(queue, store, execute, logger)
    logger.info("dedicated analyze worker stopped")


if __name__ == "__main__":
    main()
