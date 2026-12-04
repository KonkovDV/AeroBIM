"""Durable Redis Streams queue for package-analysis requests.

The API is a producer only. Each request is one stream entry that carries the
job id; the JSON payload (never pickle) sits under its own key. Workers read
through one consumer group, so a delivered entry stays in the group's pending
list until its job reaches a terminal state and a worker acknowledges it.
When a worker dies, ``XAUTOCLAIM`` hands its idle pending entries to a live
worker, which asks the job store's lease state whether to retry them.

Delivery is at-least-once: fencing in the job store rejects a second commit.
Multi-step changes run as WATCH/MULTI transactions, so a replayed enqueue or two
workers recovering the same job publish one delivery, not two.
"""

from __future__ import annotations

import json
import os
import socket
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from enum import Enum
from functools import partial
from pathlib import Path
from typing import Any, TypeVar
from uuid import uuid4

from aerobim.domain.models import (
    DrawingSource,
    RequirementSource,
    SourceKind,
    ValidationRequest,
)

_T = TypeVar("_T")

GROUP = "workers"
_MAX_TRANSACTION_ATTEMPTS = 64
_RECOVERY_PAGE = 100
_MAX_RECOVERY_PAGES = 100
_SCAN_PAGE = 500
# Bounds one migration pass while a producer on the old code keeps pushing.
_MAX_LEGACY_MOVES = 1_000_000


class AnalyzeQueuePayloadError(RuntimeError):
    """A reserved queue entry has no usable durable request payload."""

    def __init__(self, job_id: str, reason: str, *, entry_id: str | None = None) -> None:
        super().__init__(f"invalid queued analyze payload for {job_id}: {reason}")
        self.job_id = job_id
        self.entry_id = entry_id


class AnalyzeQueuePayloadConflictError(RuntimeError):
    """A different request is already queued under the same job id."""

    def __init__(self, job_id: str) -> None:
        super().__init__(f"analyze_payload_conflict for {job_id}")
        self.job_id = job_id


@dataclass(frozen=True, slots=True)
class QueueEntry:
    """One delivery in the stream: the job it carries and its entry id."""

    job_id: str
    entry_id: str


@dataclass(frozen=True, slots=True)
class QueueReservation:
    """A delivery handed to this worker, with its decoded request."""

    job_id: str
    entry_id: str
    request: ValidationRequest
    payload: str


def default_consumer_name() -> str:
    """Unique per process start: a restarted container never reuses a pending list."""

    return f"{socket.gethostname()}:{os.getpid()}:{uuid4().hex[:8]}"


class RedisAnalyzeJobQueue:
    def __init__(
        self,
        redis_url: str,
        *,
        prefix: str = "aerobim:analyze:",
        consumer: str | None = None,
    ) -> None:
        try:
            import redis
        except ModuleNotFoundError as exc:
            raise RuntimeError("analyze worker requires the redis package") from exc
        self._setup(
            redis.Redis.from_url(redis_url, decode_responses=True),
            prefix=prefix,
            consumer=consumer,
            watch_error=redis.exceptions.WatchError,
            response_error=redis.exceptions.ResponseError,
        )

    @classmethod
    def from_client(
        cls,
        client: Any,
        *,
        watch_error: type[Exception],
        response_error: type[Exception],
        prefix: str = "aerobim:analyze:",
        consumer: str | None = None,
    ) -> RedisAnalyzeJobQueue:
        """Wrap an existing client that decodes responses to ``str``."""

        queue = object.__new__(cls)
        queue._setup(
            client,
            prefix=prefix,
            consumer=consumer,
            watch_error=watch_error,
            response_error=response_error,
        )
        return queue

    def _setup(
        self,
        client: Any,
        *,
        prefix: str,
        consumer: str | None,
        watch_error: type[Exception],
        response_error: type[Exception],
    ) -> None:
        self._redis = client
        self._stream = f"{prefix}stream"
        self._live = f"{prefix}live"
        self._payload_prefix = f"{prefix}payload:"
        # Lists of the BLMOVE queue this stream replaced; drained by migrate_legacy_lists.
        self._legacy_ready = f"{prefix}ready"
        self._legacy_processing = f"{prefix}processing"
        self._group = GROUP
        self._consumer = consumer or default_consumer_name()
        self._watch_error = watch_error
        self._response_error = response_error

    @property
    def consumer(self) -> str:
        return self._consumer

    @staticmethod
    def _default(value: object) -> object:
        if isinstance(value, Path):
            return str(value)
        if isinstance(value, Enum):
            return value.value
        raise TypeError(f"Unsupported analyze request value: {type(value).__name__}")

    @classmethod
    def encode_request(cls, request: ValidationRequest) -> str:
        return json.dumps(
            asdict(request),
            default=cls._default,
            ensure_ascii=False,
            separators=(",", ":"),
        )

    @staticmethod
    def _path(value: object) -> Path | None:
        return Path(str(value)) if value not in (None, "") else None

    @classmethod
    def decode_request(cls, raw: str) -> ValidationRequest:
        decoded: object = json.loads(raw)
        if not isinstance(decoded, dict):
            raise ValueError("analyze request payload must be a JSON object")
        item: dict[str, Any] = dict(decoded)
        requirement_raw = item.pop("requirement_source")
        if not isinstance(requirement_raw, dict):
            raise ValueError("requirement_source must be a JSON object")
        requirement = dict(requirement_raw)
        requirement["path"] = cls._path(requirement.get("path"))
        requirement["source_kind"] = SourceKind(
            requirement.get("source_kind", SourceKind.STRUCTURED_TEXT)
        )
        for name in ("technical_spec_source", "calculation_source"):
            source = item.get(name)
            if source is not None:
                source = dict(source)
                source["path"] = cls._path(source.get("path"))
                source["source_kind"] = SourceKind(
                    source.get("source_kind", SourceKind.STRUCTURED_TEXT)
                )
                item[name] = RequirementSource(**source)
        drawings = []
        for source in item.get("drawing_sources") or ():
            source = dict(source)
            source["path"] = cls._path(source.get("path"))
            drawings.append(DrawingSource(**source))
        item["drawing_sources"] = tuple(drawings)
        for name in (
            "ifc_path",
            "ids_path",
            "reinforcement_report_path",
            "pd_section_path",
            "rd_section_path",
            "signature_envelope_path",
            "package_inventory_path",
        ):
            item[name] = cls._path(item.get(name))
        item["norm_rule_pack_paths"] = tuple(
            Path(str(value)) for value in item.get("norm_rule_pack_paths") or ()
        )
        item["required_signer_roles"] = tuple(item.get("required_signer_roles") or ())
        item["requirement_source"] = RequirementSource(**requirement)
        return ValidationRequest(**item)

    def _payload_key(self, job_id: str) -> str:
        return f"{self._payload_prefix}{job_id}"

    def _transact(self, keys: tuple[str, ...], body: Callable[[Any], _T]) -> _T:
        """Run ``body`` under WATCH; a concurrent write to ``keys`` reruns it."""

        with self._redis.pipeline(transaction=True) as pipe:
            for _attempt in range(_MAX_TRANSACTION_ATTEMPTS):
                try:
                    pipe.watch(*keys)
                    return body(pipe)
                except self._watch_error:
                    continue
        raise RuntimeError(f"analyze queue transaction kept losing its WATCH on {keys}")

    def ensure_group(self) -> None:
        """Create the consumer group from the first entry; an existing group stays."""

        try:
            self._redis.xgroup_create(self._stream, self._group, id="0", mkstream=True)
        except self._response_error as exc:
            if "BUSYGROUP" not in str(exc):
                raise

    def enqueue(self, job_id: str, request: ValidationRequest) -> bool:
        """Persist and publish one delivery atomically; an identical replay is idempotent.

        True: a delivery was published, for a new job or for an identical payload
        whose delivery was lost. False: an identical delivery is already live.
        A different payload under the same job id fails closed instead of
        executing the wrong request.
        """

        payload_key = self._payload_key(job_id)
        payload = self.encode_request(request)

        def body(pipe: Any) -> bool:
            current = pipe.get(payload_key)
            if current is not None and current != payload:
                raise AnalyzeQueuePayloadConflictError(job_id)
            if current is not None and pipe.sismember(self._live, job_id):
                return False
            pipe.multi()
            if current is None:
                pipe.set(payload_key, payload)
            pipe.xadd(self._stream, {"job_id": job_id})
            pipe.sadd(self._live, job_id)
            pipe.execute()
            return True

        # The group starts at entry 0, so a delivery published before the first
        # worker created it is still read.
        return self._transact((payload_key, self._live), body)

    def _missing_group(self, exc: Exception) -> bool:
        if "NOGROUP" not in str(exc):
            return False
        self.ensure_group()
        return True

    def reserve(self, timeout_seconds: int = 5) -> QueueReservation | None:
        """Block for one new delivery for this consumer; it stays pending until ack."""

        try:
            response = self._redis.xreadgroup(
                self._group,
                self._consumer,
                {self._stream: ">"},
                count=1,
                block=max(int(timeout_seconds), 1) * 1000,
            )
        except self._response_error as exc:
            if self._missing_group(exc):
                return None
            raise
        entries = _stream_entries(response)
        if not entries:
            return None
        entry_id, fields = entries[0]
        job_id = _job_id(fields)
        if not job_id:
            # Nothing routes an entry without a job id to a job record.
            self._drop_entry(str(entry_id))
            return None
        raw = self._redis.get(self._payload_key(job_id))
        if raw is None:
            raise AnalyzeQueuePayloadError(job_id, "missing", entry_id=str(entry_id))
        try:
            request = self.decode_request(str(raw))
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise AnalyzeQueuePayloadError(
                job_id, "malformed JSON request", entry_id=str(entry_id)
            ) from exc
        return QueueReservation(
            job_id=job_id, entry_id=str(entry_id), request=request, payload=str(raw)
        )

    def ack(self, job_id: str, entry_id: str | None = None) -> None:
        """Acknowledge a terminal job: drop its delivery and its payload.

        Without ``entry_id`` every entry of the job still in the stream is dropped.
        """

        entry_ids = [entry_id] if entry_id else self._entry_ids_for(job_id)
        with self._redis.pipeline(transaction=True) as pipe:
            for value in entry_ids:
                pipe.xack(self._stream, self._group, value)
                pipe.xdel(self._stream, value)
            pipe.srem(self._live, job_id)
            pipe.delete(self._payload_key(job_id))
            pipe.execute()

    def retry(self, job_id: str, entry_id: str) -> bool:
        """Publish a delivered but unfinished job again, once.

        Only an entry still pending in the group is replaced, so two workers
        that recover the same job publish one new delivery between them.
        """

        def body(pipe: Any) -> bool:
            pending = pipe.xpending_range(
                self._stream, self._group, min=entry_id, max=entry_id, count=1
            )
            if not pending:
                return False
            pipe.multi()
            pipe.xack(self._stream, self._group, entry_id)
            pipe.xdel(self._stream, entry_id)
            pipe.xadd(self._stream, {"job_id": job_id})
            pipe.sadd(self._live, job_id)
            pipe.execute()
            return True

        return self._transact((self._stream,), body)

    def recover_processing(self, *, min_idle_ms: int = 0) -> list[QueueEntry]:
        """Claim deliveries idle for at least ``min_idle_ms`` and return them.

        The claimed entries become this consumer's; the worker decides from the
        job store's lease state whether each one is acknowledged, retried or left
        pending for the worker that still holds the lease.
        """

        claimed: list[QueueEntry] = []
        cursor = "0-0"
        for _page in range(_MAX_RECOVERY_PAGES):
            try:
                response = self._redis.xautoclaim(
                    self._stream,
                    self._group,
                    self._consumer,
                    min_idle_time=max(int(min_idle_ms), 0),
                    start_id=cursor,
                    count=_RECOVERY_PAGE,
                )
            except self._response_error as exc:
                if self._missing_group(exc):
                    return claimed
                raise
            cursor = str(response[0])
            for entry_id, fields in response[1] or ():
                job_id = _job_id(fields)
                if job_id:
                    claimed.append(QueueEntry(job_id=job_id, entry_id=str(entry_id)))
                else:
                    self._drop_entry(str(entry_id))
            if cursor == "0-0":
                break
        return claimed

    def migrate_legacy_lists(self) -> int:
        """Move deliveries left in the BLMOVE ready/processing lists onto the stream.

        The oldest delivery moves first, and a job that already has a live entry
        is not published twice. Cheap when the lists are empty, so the worker
        calls it on every recovery pass and a producer still on the old code
        during a rolling upgrade loses nothing.
        """

        moved = 0
        for legacy in (self._legacy_processing, self._legacy_ready):
            move_one = partial(self._move_one, legacy=legacy)
            for _step in range(_MAX_LEGACY_MOVES):
                result = self._transact((legacy, self._live), move_one)
                if result is None:
                    break
                moved += result
        return moved

    def _move_one(self, pipe: Any, legacy: str) -> int | None:
        job_id = pipe.lindex(legacy, -1)
        if job_id is None:
            return None
        live = bool(pipe.sismember(self._live, job_id))
        pipe.multi()
        pipe.rpop(legacy)
        if not live:
            pipe.xadd(self._stream, {"job_id": job_id})
            pipe.sadd(self._live, job_id)
        pipe.execute()
        return 0 if live else 1

    def _drop_entry(self, entry_id: str) -> None:
        with self._redis.pipeline(transaction=True) as pipe:
            pipe.xack(self._stream, self._group, entry_id)
            pipe.xdel(self._stream, entry_id)
            pipe.execute()

    def _entry_ids_for(self, job_id: str) -> list[str]:
        found: list[str] = []
        start = "-"
        while True:
            page = self._redis.xrange(self._stream, min=start, max="+", count=_SCAN_PAGE)
            if not page:
                return found
            for entry_id, fields in page:
                if _job_id(fields) == job_id:
                    found.append(str(entry_id))
            if len(page) < _SCAN_PAGE:
                return found
            start = f"({page[-1][0]}"


def _job_id(fields: object) -> str:
    if not isinstance(fields, Mapping):
        return ""
    return str(fields.get("job_id") or "")


def _stream_entries(response: object) -> list[tuple[str, Any]]:
    """Entries of the single stream read, from a RESP2 list or a RESP3 map."""

    if not response:
        return []
    if isinstance(response, Mapping):
        for value in response.values():
            # RESP3 nests the entry list one level deeper.
            if value and isinstance(value[0], list):
                return list(value[0])
            return list(value or [])
        return []
    if not isinstance(response, list | tuple):
        return []
    _name, entries = response[0]
    return list(entries or [])


__all__ = [
    "GROUP",
    "AnalyzeQueuePayloadConflictError",
    "AnalyzeQueuePayloadError",
    "QueueEntry",
    "QueueReservation",
    "RedisAnalyzeJobQueue",
    "default_consumer_name",
]
