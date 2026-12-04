"""P1.2 against a real Redis server: the stream commands, not the stand-in.

Runs where both the ``redis`` client (the worker image installs it) and a
``redis-server`` binary exist; elsewhere it is skipped before any assertion.
The same rules are covered on every run by ``test_redis_analyze_job_queue.py``
over the in-memory stand-in.
"""

from __future__ import annotations

import shutil
import socket
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from aerobim.domain.models import RequirementSource, ValidationRequest
from aerobim.infrastructure.adapters.redis_analyze_job_queue import (
    GROUP,
    AnalyzeQueuePayloadConflictError,
    QueueEntry,
    RedisAnalyzeJobQueue,
)

redis = pytest.importorskip("redis", reason="the redis client ships with the worker image only")
_SERVER = shutil.which("redis-server")
if _SERVER is None:
    pytest.skip("no redis-server binary on this host", allow_module_level=True)

STREAM = "aerobim:analyze:stream"


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


@pytest.fixture
def redis_url(tmp_path: Path) -> Iterator[str]:
    port = _free_port()
    server = subprocess.Popen(
        [
            str(_SERVER),
            "--port",
            str(port),
            "--bind",
            "127.0.0.1",
            "--save",
            "",
            "--appendonly",
            "no",
            "--dir",
            str(tmp_path),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    url = f"redis://127.0.0.1:{port}/0"
    client = redis.Redis.from_url(url)
    try:
        for _ in range(100):
            try:
                client.ping()
                break
            except redis.exceptions.ConnectionError:
                time.sleep(0.05)
        yield url
    finally:
        client.close()
        server.terminate()
        server.wait(timeout=10)


def _request(request_id: str = "req-1", text: str = "REQ") -> ValidationRequest:
    return ValidationRequest(
        request_id=request_id, ifc_path=None, requirement_source=RequirementSource(text=text)
    )


def test_publish_reserve_retry_and_ack_on_a_real_stream(redis_url: str) -> None:
    producer = RedisAnalyzeJobQueue(redis_url, consumer="api")
    worker = RedisAnalyzeJobQueue(redis_url, consumer="worker-a")
    client = redis.Redis.from_url(redis_url, decode_responses=True)

    assert producer.enqueue("job-1", _request()) is True
    assert producer.enqueue("job-1", _request()) is False
    with pytest.raises(AnalyzeQueuePayloadConflictError):
        producer.enqueue("job-1", _request(text="OTHER"))

    assert worker.reserve(timeout_seconds=1) is None  # creates the group from entry 0
    reserved = worker.reserve(timeout_seconds=1)
    assert reserved is not None and reserved.request == _request()
    assert worker.reserve(timeout_seconds=1) is None

    assert worker.retry(reserved.job_id, reserved.entry_id) is True
    assert worker.retry(reserved.job_id, reserved.entry_id) is False
    again = worker.reserve(timeout_seconds=1)
    assert again is not None and again.entry_id != reserved.entry_id

    worker.ack(again.job_id, again.entry_id)
    assert client.xlen(STREAM) == 0
    assert client.xpending(STREAM, GROUP)["pending"] == 0
    assert client.exists("aerobim:analyze:payload:job-1") == 0


def test_a_dead_workers_idle_delivery_is_claimed_by_a_live_one(redis_url: str) -> None:
    dead = RedisAnalyzeJobQueue(redis_url, consumer="worker-dead")
    live = RedisAnalyzeJobQueue(redis_url, consumer="worker-live")
    dead.ensure_group()
    dead.enqueue("job-1", _request())
    reserved = dead.reserve(timeout_seconds=1)
    assert reserved is not None

    assert live.recover_processing(min_idle_ms=60_000) == []
    time.sleep(0.2)
    claimed = live.recover_processing(min_idle_ms=100)

    assert claimed == [QueueEntry(job_id="job-1", entry_id=reserved.entry_id)]
    client = redis.Redis.from_url(redis_url, decode_responses=True)
    (row,) = client.xpending_range(STREAM, GROUP, min="-", max="+", count=10)
    assert row["consumer"] == "worker-live"


def test_legacy_lists_move_onto_the_real_stream(redis_url: str) -> None:
    queue = RedisAnalyzeJobQueue(redis_url, consumer="worker-a")
    queue.ensure_group()
    client = redis.Redis.from_url(redis_url, decode_responses=True)
    client.lpush("aerobim:analyze:ready", "job-old", "job-new")
    client.set("aerobim:analyze:payload:job-old", RedisAnalyzeJobQueue.encode_request(_request()))

    assert queue.migrate_legacy_lists() == 2
    assert client.exists("aerobim:analyze:ready") == 0
    first = queue.reserve(timeout_seconds=1)
    assert first is not None and first.job_id == "job-old"
