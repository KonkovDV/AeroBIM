"""P1.2: the analyze queue is a Redis stream read through one consumer group.

The rules are written here apart from the code: one live delivery per job, a
replay never publishes twice, a delivery stays pending until its job is
terminal, a dead worker's idle delivery is claimed by a live one, two workers
retrying the same job publish once, and the BLMOVE lists drain onto the stream.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from _fake_redis_streams import FakeRedisStreams, FakeResponseError, FakeWatchError

from aerobim.domain.models import (
    DrawingSource,
    RequirementSource,
    SourceKind,
    ValidationRequest,
)
from aerobim.infrastructure.adapters.redis_analyze_job_queue import (
    GROUP,
    AnalyzeQueuePayloadConflictError,
    AnalyzeQueuePayloadError,
    QueueEntry,
    RedisAnalyzeJobQueue,
)

STREAM = "aerobim:analyze:stream"
LIVE = "aerobim:analyze:live"
PAYLOAD = "aerobim:analyze:payload:"
READY = "aerobim:analyze:ready"
PROCESSING = "aerobim:analyze:processing"


def _queue(fake: FakeRedisStreams, consumer: str = "worker-a") -> RedisAnalyzeJobQueue:
    queue = RedisAnalyzeJobQueue.from_client(
        fake,
        watch_error=FakeWatchError,
        response_error=FakeResponseError,
        consumer=consumer,
    )
    queue.ensure_group()
    return queue


def _request(request_id: str = "req-1", text: str = "REQ") -> ValidationRequest:
    return ValidationRequest(
        request_id=request_id,
        ifc_path=None,
        requirement_source=RequirementSource(text=text),
    )


def _stream_jobs(fake: FakeRedisStreams) -> list[str]:
    return [fields["job_id"] for _entry, fields in fake.xrange(STREAM)]


def test_request_json_round_trip_preserves_paths_enums_and_tuples() -> None:
    request = ValidationRequest(
        request_id="req-queue",
        ifc_path=Path("/data/samples/model.ifc"),
        requirement_source=RequirementSource(
            text="REQ-1|IFCWALL|Pset|Name|x",
            path=Path("/data/samples/requirements.txt"),
            source_kind=SourceKind.STRUCTURED_TEXT,
        ),
        drawing_sources=(
            DrawingSource(
                path=Path("/data/samples/A-101.pdf"),
                sheet_id="A-101",
            ),
        ),
        ids_path=Path("/data/samples/rules.ids"),
        norm_rule_pack_paths=(Path("/data/samples/rules.json"),),
        required_signer_roles=("author", "checker"),
        tenant_id="tenant-a",
    )

    restored = RedisAnalyzeJobQueue.decode_request(RedisAnalyzeJobQueue.encode_request(request))

    assert restored == request
    assert isinstance(restored.ifc_path, Path)
    assert restored.requirement_source.source_kind is SourceKind.STRUCTURED_TEXT


def test_payload_is_json_not_pickle() -> None:
    encoded = RedisAnalyzeJobQueue.encode_request(_request("req-json"))
    assert encoded.startswith("{")
    assert "req-json" in encoded


def test_enqueue_publishes_one_entry_and_stores_the_payload() -> None:
    fake = FakeRedisStreams()
    queue = _queue(fake)

    assert queue.enqueue("job-1", _request()) is True

    assert _stream_jobs(fake) == ["job-1"]
    assert fake.sismember(LIVE, "job-1")
    assert RedisAnalyzeJobQueue.decode_request(fake.strings[PAYLOAD + "job-1"]) == _request()


def test_identical_replay_of_a_live_delivery_publishes_nothing() -> None:
    fake = FakeRedisStreams()
    queue = _queue(fake)
    queue.enqueue("job-1", _request())

    assert queue.enqueue("job-1", _request()) is False
    assert queue.reserve() is not None
    # Still live while pending: a replay during execution does not duplicate it.
    assert queue.enqueue("job-1", _request()) is False
    assert _stream_jobs(fake) == ["job-1"]


def test_identical_replay_republishes_a_lost_delivery() -> None:
    fake = FakeRedisStreams()
    queue = _queue(fake)
    fake.set(PAYLOAD + "job-1", RedisAnalyzeJobQueue.encode_request(_request()))

    assert queue.enqueue("job-1", _request()) is True
    assert _stream_jobs(fake) == ["job-1"]


def test_a_different_payload_under_the_same_job_id_fails_closed() -> None:
    fake = FakeRedisStreams()
    queue = _queue(fake)
    queue.enqueue("job-1", _request(text="REQ-A"))

    with pytest.raises(AnalyzeQueuePayloadConflictError):
        queue.enqueue("job-1", _request(text="REQ-B"))
    assert _stream_jobs(fake) == ["job-1"]
    assert "REQ-A" in fake.strings[PAYLOAD + "job-1"]


def test_a_concurrent_enqueue_between_read_and_commit_publishes_once() -> None:
    fake = FakeRedisStreams()
    first = _queue(fake, "api-1")
    second = _queue(fake, "api-2")
    fake.before_exec = lambda: second.enqueue("job-1", _request())

    # The first transaction loses its WATCH, reruns, and finds the live delivery.
    assert first.enqueue("job-1", _request()) is False
    assert _stream_jobs(fake) == ["job-1"]


def test_reserve_hands_out_each_delivery_once_and_keeps_it_pending() -> None:
    fake = FakeRedisStreams()
    queue = _queue(fake)
    queue.enqueue("job-1", _request("req-1"))
    queue.enqueue("job-2", _request("req-2"))

    first = queue.reserve()
    second = _queue(fake, "worker-b").reserve()

    assert first is not None and second is not None
    assert (first.job_id, second.job_id) == ("job-1", "job-2")
    assert first.request == _request("req-1")
    assert first.payload == fake.strings[PAYLOAD + "job-1"]
    assert queue.reserve() is None
    pending = fake.xpending_range(STREAM, GROUP, "-", "+", 10)
    assert {row["message_id"]: row["consumer"] for row in pending} == {
        first.entry_id: "worker-a",
        second.entry_id: "worker-b",
    }


def test_a_delivery_published_before_the_group_existed_is_read() -> None:
    fake = FakeRedisStreams()
    producer = RedisAnalyzeJobQueue.from_client(
        fake, watch_error=FakeWatchError, response_error=FakeResponseError, consumer="api"
    )
    producer.enqueue("job-early", _request())

    worker = RedisAnalyzeJobQueue.from_client(
        fake, watch_error=FakeWatchError, response_error=FakeResponseError, consumer="worker"
    )
    assert worker.reserve() is None  # NOGROUP: the worker creates the group from entry 0
    reserved = worker.reserve()
    assert reserved is not None and reserved.job_id == "job-early"


def test_ensure_group_keeps_an_existing_group() -> None:
    fake = FakeRedisStreams()
    queue = _queue(fake)
    queue.enqueue("job-1", _request())
    assert queue.reserve() is not None

    queue.ensure_group()

    assert len(fake.xpending_range(STREAM, GROUP, "-", "+", 10)) == 1


def test_ack_drops_the_delivery_the_payload_and_the_live_mark() -> None:
    fake = FakeRedisStreams()
    queue = _queue(fake)
    queue.enqueue("job-1", _request())
    reserved = queue.reserve()
    assert reserved is not None

    queue.ack(reserved.job_id, reserved.entry_id)

    assert _stream_jobs(fake) == []
    assert fake.xpending_range(STREAM, GROUP, "-", "+", 10) == []
    assert PAYLOAD + "job-1" not in fake.strings
    assert not fake.sismember(LIVE, "job-1")


def test_ack_without_entry_id_finds_the_entries_of_the_job() -> None:
    fake = FakeRedisStreams()
    queue = _queue(fake)
    queue.enqueue("job-1", _request("req-1"))
    queue.enqueue("job-2", _request("req-2"))

    queue.ack("job-1")

    assert _stream_jobs(fake) == ["job-2"]


def test_retry_replaces_a_pending_delivery_with_one_new_entry() -> None:
    fake = FakeRedisStreams()
    queue = _queue(fake)
    queue.enqueue("job-1", _request())
    reserved = queue.reserve()
    assert reserved is not None

    assert queue.retry(reserved.job_id, reserved.entry_id) is True

    assert _stream_jobs(fake) == ["job-1"]
    assert fake.xpending_range(STREAM, GROUP, "-", "+", 10) == []
    again = queue.reserve()
    assert again is not None and again.job_id == "job-1"
    assert again.entry_id != reserved.entry_id


def test_retry_of_an_entry_that_is_no_longer_pending_does_nothing() -> None:
    fake = FakeRedisStreams()
    queue = _queue(fake)
    queue.enqueue("job-1", _request())
    reserved = queue.reserve()
    assert reserved is not None
    queue.ack(reserved.job_id, reserved.entry_id)

    assert queue.retry(reserved.job_id, reserved.entry_id) is False
    assert _stream_jobs(fake) == []


def test_two_workers_retrying_the_same_job_publish_once() -> None:
    fake = FakeRedisStreams()
    worker_a = _queue(fake, "worker-a")
    worker_b = _queue(fake, "worker-b")
    worker_a.enqueue("job-1", _request())
    reserved = worker_a.reserve()
    assert reserved is not None
    # Worker B commits its retry while worker A sits between its check and commit.
    fake.before_exec = lambda: worker_b.retry(reserved.job_id, reserved.entry_id)

    assert worker_a.retry(reserved.job_id, reserved.entry_id) is False
    assert _stream_jobs(fake) == ["job-1"]


def test_recover_processing_claims_only_idle_deliveries() -> None:
    fake = FakeRedisStreams()
    dead = _queue(fake, "worker-dead")
    live = _queue(fake, "worker-live")
    dead.enqueue("job-1", _request())
    reserved = dead.reserve()
    assert reserved is not None

    fake.now_ms += 5_000
    assert live.recover_processing(min_idle_ms=30_000) == []

    fake.now_ms += 30_000
    claimed = live.recover_processing(min_idle_ms=30_000)

    assert claimed == [QueueEntry(job_id="job-1", entry_id=reserved.entry_id)]
    (pending,) = fake.xpending_range(STREAM, GROUP, "-", "+", 10)
    assert pending["consumer"] == "worker-live"


def test_recover_processing_pages_through_every_pending_delivery() -> None:
    fake = FakeRedisStreams()
    queue = _queue(fake)
    for index in range(250):
        queue.enqueue(f"job-{index}", _request(f"req-{index}"))
    assert fake.xreadgroup(GROUP, "worker-dead", {STREAM: ">"}, count=1000) is not None

    claimed = queue.recover_processing(min_idle_ms=0)

    assert sorted(entry.job_id for entry in claimed) == sorted(f"job-{i}" for i in range(250))


def test_recover_processing_drops_a_pending_entry_without_a_job_id() -> None:
    fake = FakeRedisStreams()
    queue = _queue(fake)
    fake.xadd(STREAM, {"other": "x"})
    assert fake.xreadgroup(GROUP, "worker-dead", {STREAM: ">"}, count=1) is not None

    assert queue.recover_processing(min_idle_ms=0) == []
    assert fake.xpending_range(STREAM, GROUP, "-", "+", 10) == []
    assert _stream_jobs(fake) == []


def test_reserve_attributes_a_missing_payload_to_its_job_and_entry() -> None:
    fake = FakeRedisStreams()
    queue = _queue(fake)
    queue.enqueue("job-poison", _request())
    del fake.strings[PAYLOAD + "job-poison"]

    with pytest.raises(AnalyzeQueuePayloadError) as caught:
        queue.reserve(timeout_seconds=7)

    assert caught.value.job_id == "job-poison"
    (pending,) = fake.xpending_range(STREAM, GROUP, "-", "+", 10)
    assert caught.value.entry_id == pending["message_id"]


@pytest.mark.parametrize("payload", ["null", "[]", '"string"', '{"requirement_source": []}'])
def test_reserve_rejects_non_object_or_malformed_request(payload: str) -> None:
    fake = FakeRedisStreams()
    queue = _queue(fake)
    queue.enqueue("job-malformed", _request())
    fake.strings[PAYLOAD + "job-malformed"] = payload

    with pytest.raises(AnalyzeQueuePayloadError) as caught:
        queue.reserve()
    assert caught.value.job_id == "job-malformed"


def test_legacy_lists_drain_onto_the_stream_oldest_first_without_duplicates() -> None:
    fake = FakeRedisStreams()
    queue = _queue(fake)
    # LPUSH put the newest at the head; BLMOVE took from the tail.
    fake.lpush(READY, "job-old", "job-new")
    fake.lpush(PROCESSING, "job-running")
    queue.enqueue("job-new", _request())

    assert queue.migrate_legacy_lists() == 2

    assert _stream_jobs(fake) == ["job-new", "job-running", "job-old"]
    assert fake.lists.get(READY, []) == [] and fake.lists.get(PROCESSING, []) == []
    assert queue.migrate_legacy_lists() == 0
