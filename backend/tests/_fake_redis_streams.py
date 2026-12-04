"""In-memory stand-in for the Redis commands the analyze queue uses.

It keeps the semantics the queue relies on: a consumer group with a pending
entries list, ``XAUTOCLAIM`` by idle time, and WATCH/MULTI/EXEC that aborts
when a watched key changed. The clock is ``now_ms`` and moves only when a test
moves it. A real server is exercised by ``test_redis_stream_queue_live.py``.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any


class FakeWatchError(Exception):
    pass


class FakeResponseError(Exception):
    pass


@dataclass
class _Pending:
    consumer: str
    delivered_ms: int
    count: int = 1


@dataclass
class _Group:
    last_delivered: tuple[int, int] = (0, 0)
    pending: dict[str, _Pending] = field(default_factory=dict)


def _parse_id(entry_id: str) -> tuple[int, int]:
    ms, _, seq = entry_id.partition("-")
    return int(ms), int(seq or 0)


class FakeRedisStreams:
    def __init__(self) -> None:
        self.strings: dict[str, str] = {}
        self.sets: dict[str, set[str]] = {}
        self.lists: dict[str, list[str]] = {}
        self.streams: dict[str, dict[str, dict[str, str]]] = {}
        self.groups: dict[tuple[str, str], _Group] = {}
        self.versions: dict[str, int] = {}
        self.now_ms = 1_000
        self._seq = 0
        # Runs once just before the next EXEC validates its WATCH: a competing
        # client writing between the read and the commit.
        self.before_exec: Callable[[], None] | None = None

    # -- bookkeeping -------------------------------------------------------
    def _touch(self, key: str) -> None:
        self.versions[key] = self.versions.get(key, 0) + 1

    def _group(self, stream: str, group: str) -> _Group:
        found = self.groups.get((stream, group))
        if found is None:
            raise FakeResponseError(f"NOGROUP No such key '{stream}' or consumer group '{group}'")
        return found

    # -- strings, sets, lists ------------------------------------------------
    def get(self, key: str) -> str | None:
        return self.strings.get(key)

    def set(self, key: str, value: str, nx: bool = False) -> bool | None:
        if nx and key in self.strings:
            return None
        self.strings[key] = value
        self._touch(key)
        return True

    def delete(self, *keys: str) -> int:
        removed = 0
        for key in keys:
            for table in (self.strings, self.sets, self.lists, self.streams):
                if key in table:
                    del table[key]
                    removed += 1
            self._touch(key)
        return removed

    def sismember(self, key: str, member: str) -> bool:
        return member in self.sets.get(key, set())

    def sadd(self, key: str, *members: str) -> int:
        bucket = self.sets.setdefault(key, set())
        added = len(set(members) - bucket)
        bucket.update(members)
        self._touch(key)
        return added

    def srem(self, key: str, *members: str) -> int:
        bucket = self.sets.get(key, set())
        removed = len(bucket & set(members))
        bucket.difference_update(members)
        self._touch(key)
        return removed

    def lpush(self, key: str, *values: str) -> int:
        bucket = self.lists.setdefault(key, [])
        for value in values:
            bucket.insert(0, value)
        self._touch(key)
        return len(bucket)

    def lindex(self, key: str, index: int) -> str | None:
        bucket = self.lists.get(key, [])
        try:
            return bucket[index]
        except IndexError:
            return None

    def rpop(self, key: str) -> str | None:
        bucket = self.lists.get(key, [])
        if not bucket:
            return None
        value = bucket.pop()
        self._touch(key)
        return value

    # -- streams -----------------------------------------------------------
    def xgroup_create(
        self, name: str, groupname: str, id: str = "$", mkstream: bool = False
    ) -> bool:
        if name not in self.streams:
            if not mkstream:
                raise FakeResponseError("ERR The XGROUP subcommand requires the key to exist")
            self.streams[name] = {}
        if (name, groupname) in self.groups:
            raise FakeResponseError("BUSYGROUP Consumer Group name already exists")
        start = (0, 0) if id == "0" else self._last_id(name)
        self.groups[(name, groupname)] = _Group(last_delivered=start)
        return True

    def _last_id(self, name: str) -> tuple[int, int]:
        ids = [_parse_id(value) for value in self.streams.get(name, {})]
        return max(ids) if ids else (0, 0)

    def xadd(self, name: str, fields: dict[str, str], id: str = "*") -> str:
        assert id == "*"
        self._seq += 1
        entry_id = f"{self._seq}-0"
        self.streams.setdefault(name, {})[entry_id] = dict(fields)
        self._touch(name)
        return entry_id

    def xdel(self, name: str, *ids: str) -> int:
        stream = self.streams.get(name, {})
        removed = sum(1 for value in ids if stream.pop(value, None) is not None)
        self._touch(name)
        return removed

    def xack(self, name: str, groupname: str, *ids: str) -> int:
        group = self.groups.get((name, groupname))
        if group is None:
            return 0
        return sum(1 for value in ids if group.pending.pop(value, None) is not None)

    def xrange(
        self, name: str, min: str = "-", max: str = "+", count: int | None = None
    ) -> list[tuple[str, dict[str, str]]]:
        low = (0, 0)
        exclusive = False
        if min not in ("-", ""):
            exclusive = min.startswith("(")
            low = _parse_id(min.lstrip("("))
        high = (2**63, 2**63) if max == "+" else _parse_id(max)
        rows = []
        for entry_id in sorted(self.streams.get(name, {}), key=_parse_id):
            parsed = _parse_id(entry_id)
            if parsed < low or (exclusive and parsed == low) or parsed > high:
                continue
            rows.append((entry_id, dict(self.streams[name][entry_id])))
            if count is not None and len(rows) >= count:
                break
        return rows

    def xreadgroup(
        self,
        groupname: str,
        consumername: str,
        streams: dict[str, str],
        count: int | None = None,
        block: int | None = None,
        noack: bool = False,
    ) -> list[list[Any]] | None:
        _ = (block, noack)
        ((name, start),) = streams.items()
        assert start == ">"
        group = self._group(name, groupname)
        delivered = []
        for entry_id in sorted(self.streams.get(name, {}), key=_parse_id):
            if _parse_id(entry_id) <= group.last_delivered:
                continue
            group.last_delivered = _parse_id(entry_id)
            group.pending[entry_id] = _Pending(consumer=consumername, delivered_ms=self.now_ms)
            delivered.append((entry_id, dict(self.streams[name][entry_id])))
            if count is not None and len(delivered) >= count:
                break
        return [[name, delivered]] if delivered else None

    def xpending_range(
        self,
        name: str,
        groupname: str,
        min: str,
        max: str,
        count: int,
        consumername: str | None = None,
        idle: int | None = None,
    ) -> list[dict[str, Any]]:
        _ = idle
        group = self._group(name, groupname)
        low = (0, 0) if min == "-" else _parse_id(min)
        high = (2**63, 2**63) if max == "+" else _parse_id(max)
        rows = []
        for entry_id in sorted(group.pending, key=_parse_id):
            item = group.pending[entry_id]
            if not low <= _parse_id(entry_id) <= high:
                continue
            if consumername is not None and item.consumer != consumername:
                continue
            rows.append(
                {
                    "message_id": entry_id,
                    "consumer": item.consumer,
                    "time_since_delivered": self.now_ms - item.delivered_ms,
                    "times_delivered": item.count,
                }
            )
            if len(rows) >= count:
                break
        return rows

    def xautoclaim(
        self,
        name: str,
        groupname: str,
        consumername: str,
        min_idle_time: int,
        start_id: str = "0-0",
        count: int | None = None,
        justid: bool = False,
    ) -> list[Any]:
        _ = justid
        group = self._group(name, groupname)
        start = _parse_id(start_id)
        claimed: list[tuple[str, dict[str, str]]] = []
        deleted: list[str] = []
        ordered = sorted(group.pending, key=_parse_id)
        cursor = "0-0"
        for index, entry_id in enumerate(ordered):
            if _parse_id(entry_id) < start:
                continue
            item = group.pending[entry_id]
            if self.now_ms - item.delivered_ms < min_idle_time:
                continue
            if count is not None and len(claimed) + len(deleted) >= count:
                cursor = ordered[index]
                break
            fields = self.streams.get(name, {}).get(entry_id)
            if fields is None:
                # Redis 7: an entry deleted from the stream leaves the PEL here.
                del group.pending[entry_id]
                deleted.append(entry_id)
                continue
            item.consumer = consumername
            item.delivered_ms = self.now_ms
            item.count += 1
            claimed.append((entry_id, dict(fields)))
        return [cursor, claimed, deleted]

    # -- transactions --------------------------------------------------------
    def pipeline(self, transaction: bool = True) -> FakePipeline:
        _ = transaction
        return FakePipeline(self)


class FakePipeline:
    def __init__(self, redis: FakeRedisStreams) -> None:
        self._redis = redis
        self._watched: dict[str, int] = {}
        self._queue: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []
        self._buffering = False

    def __enter__(self) -> FakePipeline:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.reset()

    def reset(self) -> None:
        self._watched = {}
        self._queue = []
        self._buffering = False

    def watch(self, *keys: str) -> None:
        for key in keys:
            self._watched[key] = self._redis.versions.get(key, 0)

    def unwatch(self) -> None:
        self._watched = {}

    def multi(self) -> None:
        self._buffering = True

    def execute(self) -> list[Any]:
        hook = self._redis.before_exec
        if hook is not None:
            self._redis.before_exec = None
            hook()
        try:
            for key, version in self._watched.items():
                if self._redis.versions.get(key, 0) != version:
                    raise FakeWatchError(key)
            return [
                getattr(self._redis, name)(*args, **kwargs) for name, args, kwargs in self._queue
            ]
        finally:
            self.reset()

    def __getattr__(self, name: str) -> Callable[..., Any]:
        command = getattr(self._redis, name)

        def call(*args: Any, **kwargs: Any) -> Any:
            if self._buffering or not self._watched:
                self._queue.append((name, args, kwargs))
                return self
            return command(*args, **kwargs)

        return call
