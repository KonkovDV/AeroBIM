"""P1.2: each analyze job runs in a fresh child process.

A crash inside a job ends the child, not the worker, and leaves the delivery
pending with the job's lease, so lease recovery retries it. The worker loop is
driven here with the stream queue over the in-memory Redis stand-in.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import _worker_child_targets as targets
import pytest
from _fake_redis_streams import FakeRedisStreams, FakeResponseError, FakeWatchError

from aerobim.domain.models import JobStatus, RequirementSource, ValidationRequest
from aerobim.infrastructure.adapters.redis_analyze_job_queue import (
    GROUP,
    QueueReservation,
    RedisAnalyzeJobQueue,
)
from aerobim.worker import TIMEOUT_EXIT_CODE, process_next, recover, run_job_in_child

STREAM = "aerobim:analyze:stream"


def test_the_job_runs_in_another_process(tmp_path: Path) -> None:
    marker = tmp_path / "pid.txt"
    assert run_job_in_child("job-1", str(marker), target=targets.write_pid) == 0
    job_id, pid = marker.read_text(encoding="utf-8").split(":")
    assert job_id == "job-1"
    assert int(pid) != os.getpid()


def test_a_crashing_job_ends_its_child_not_the_worker() -> None:
    assert run_job_in_child("job-1", "", target=targets.crash) == 3


def test_an_exception_that_escapes_the_job_is_a_nonzero_exit() -> None:
    assert run_job_in_child("job-1", "", target=targets.raise_error) == 1


def test_a_job_past_its_time_limit_is_stopped(tmp_path: Path) -> None:
    marker = tmp_path / "started.txt"
    code = run_job_in_child("job-1", str(marker), timeout_seconds=3.0, target=targets.hang)
    assert code == TIMEOUT_EXIT_CODE
    assert marker.read_text(encoding="utf-8") == "started"


@dataclass
class _Job:
    status: JobStatus


class _Store:
    def __init__(self, **statuses: JobStatus) -> None:
        self.jobs = {job_id: _Job(status) for job_id, status in statuses.items()}
        self.failed: list[tuple[str, str]] = []
        self.recovery_calls = 0

    def get(self, job_id: str) -> _Job | None:
        return self.jobs.get(job_id)

    def mark_failed(self, job_id: str, message: str) -> _Job | None:
        self.failed.append((job_id, message))
        job = self.jobs.get(job_id)
        if job is None:
            return None
        job.status = JobStatus.FAILED
        return job

    def reclaim_stale_running(self) -> list[Any]:
        self.recovery_calls += 1
        return []

    def requeue_abandoned_failures(self) -> list[Any]:
        return []


class _Logger:
    def __init__(self) -> None:
        self.errors: list[tuple[str, dict[str, Any]]] = []

    def error(self, message: str, **fields: Any) -> None:
        self.errors.append((message, fields))

    def info(self, message: str, **fields: Any) -> None:
        _ = (message, fields)


def _queue(fake: FakeRedisStreams, consumer: str = "worker-a") -> RedisAnalyzeJobQueue:
    queue = RedisAnalyzeJobQueue.from_client(
        fake, watch_error=FakeWatchError, response_error=FakeResponseError, consumer=consumer
    )
    queue.ensure_group()
    return queue


def _request() -> ValidationRequest:
    return ValidationRequest(
        request_id="req-1", ifc_path=None, requirement_source=RequirementSource(text="REQ")
    )


def _pending(fake: FakeRedisStreams) -> list[str]:
    return [row["message_id"] for row in fake.xpending_range(STREAM, GROUP, "-", "+", 100)]


def test_a_terminal_job_is_acknowledged() -> None:
    fake = FakeRedisStreams()
    queue = _queue(fake)
    queue.enqueue("job-1", _request())
    store = _Store(**{"job-1": JobStatus.QUEUED})
    seen: list[QueueReservation] = []

    def execute(reserved: QueueReservation) -> int:
        seen.append(reserved)
        store.jobs[reserved.job_id].status = JobStatus.SUCCEEDED
        return 0

    assert process_next(queue, store, execute, _Logger()) is True

    assert [item.job_id for item in seen] == ["job-1"]
    assert seen[0].payload == RedisAnalyzeJobQueue.encode_request(_request())
    assert _pending(fake) == []
    assert fake.xrange(STREAM) == []


def test_a_crashed_child_leaves_the_delivery_pending_for_lease_recovery() -> None:
    fake = FakeRedisStreams()
    queue = _queue(fake)
    queue.enqueue("job-1", _request())
    store = _Store(**{"job-1": JobStatus.QUEUED})
    logger = _Logger()

    def execute(reserved: QueueReservation) -> int:
        store.jobs[reserved.job_id].status = JobStatus.RUNNING
        return -9

    assert process_next(queue, store, execute, logger) is True

    assert len(_pending(fake)) == 1
    assert store.failed == []
    assert logger.errors == [
        ("analyze job process ended abnormally", {"job_id": "job-1", "exit_code": -9})
    ]


def test_an_empty_queue_reserves_nothing() -> None:
    fake = FakeRedisStreams()
    called: list[QueueReservation] = []
    assert process_next(_queue(fake), _Store(), called.append, _Logger()) is False  # type: ignore[arg-type]
    assert called == []


def test_a_poison_payload_fails_the_job_and_drops_the_delivery() -> None:
    fake = FakeRedisStreams()
    queue = _queue(fake)
    queue.enqueue("job-1", _request())
    fake.strings["aerobim:analyze:payload:job-1"] = "[]"
    store = _Store(**{"job-1": JobStatus.QUEUED})

    def execute(_reserved: QueueReservation) -> int:
        raise AssertionError("a poison payload must not run")

    assert process_next(queue, store, execute, _Logger()) is True

    assert store.failed == [("job-1", "durable_queue_payload_invalid")]
    assert _pending(fake) == []
    assert fake.xrange(STREAM) == []


@pytest.mark.parametrize(
    ("status", "pending_after", "stream_jobs_after"),
    [
        (JobStatus.SUCCEEDED, 0, []),
        (JobStatus.DEAD_LETTER, 0, []),
        (JobStatus.QUEUED, 0, ["job-1"]),
        (JobStatus.RUNNING, 1, ["job-1"]),
    ],
)
def test_recovery_settles_an_idle_delivery_by_the_job_state(
    status: JobStatus, pending_after: int, stream_jobs_after: list[str]
) -> None:
    fake = FakeRedisStreams()
    dead = _queue(fake, "worker-dead")
    dead.enqueue("job-1", _request())
    reserved = dead.reserve()
    assert reserved is not None
    fake.now_ms += 60_000
    store = _Store(**{"job-1": status})

    recover(_queue(fake, "worker-live"), store, min_idle_ms=15_000)

    assert store.recovery_calls == 1
    assert len(_pending(fake)) == pending_after
    assert [fields["job_id"] for _id, fields in fake.xrange(STREAM)] == stream_jobs_after
    if status is JobStatus.QUEUED:
        again = _queue(fake, "worker-live").reserve()
        assert again is not None and again.entry_id != reserved.entry_id


def test_recovery_drains_the_legacy_lists() -> None:
    fake = FakeRedisStreams()
    queue = _queue(fake)
    fake.lpush("aerobim:analyze:ready", "job-legacy")
    fake.set(
        "aerobim:analyze:payload:job-legacy",
        RedisAnalyzeJobQueue.encode_request(replace(_request(), request_id="req-legacy")),
    )

    recover(queue, _Store(), min_idle_ms=15_000)

    reserved = queue.reserve()
    assert reserved is not None
    assert (reserved.job_id, reserved.request.request_id) == ("job-legacy", "req-legacy")
