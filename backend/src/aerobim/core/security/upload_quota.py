"""Per-tenant upload quota accounting (filesystem counter)."""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TypeVar

from aerobim.core.security.tenant_id import normalize_tenant_id, tenant_id_or_empty

_LOCK_ATTEMPTS = 50
_LOCK_SLEEP_S = 0.02
_LOCK_STALE_S = 120.0

_T = TypeVar("_T")


class UploadQuotaExceeded(ValueError):
    """Raised when a tenant exceeds configured upload quotas."""


@dataclass(frozen=True)
class QuotaSnapshot:
    tenant_id: str
    day: str
    upload_count: int
    bytes_used: int
    max_uploads: int | None
    max_bytes: int | None


class FilesystemUploadQuotaStore:
    """Day-bucketed counters under ``storage_dir/quotas/<tenant>/<YYYY-MM-DD>.json``."""

    def __init__(
        self,
        storage_dir: Path,
        *,
        max_uploads_per_day: int | None = None,
        max_bytes_per_day: int | None = None,
        fail_closed: bool = False,
    ) -> None:
        self._root = storage_dir / "quotas"
        self._root.mkdir(parents=True, exist_ok=True)
        self._max_uploads = (
            max_uploads_per_day if max_uploads_per_day and max_uploads_per_day > 0 else None
        )
        self._max_bytes = max_bytes_per_day if max_bytes_per_day and max_bytes_per_day > 0 else None
        self._fail_closed = fail_closed
        self._last_reconcile_mono = 0.0
        self._reconcile_min_interval_s = 30.0

    def _day(self) -> str:
        return datetime.now(tz=UTC).strftime("%Y-%m-%d")

    def _path(self, tenant_id: str, day: str) -> Path:
        from aerobim.core.security.path_jail import PathJailError, safe_storage_token

        raw = normalize_tenant_id(tenant_id) or "anonymous"
        try:
            safe = safe_storage_token(raw)
        except PathJailError as exc:
            raise UploadQuotaExceeded(f"Invalid tenant for quota accounting: {exc}") from exc
        folder = (self._root / safe).resolve()
        if not folder.is_relative_to(self._root.resolve()):
            raise UploadQuotaExceeded("Quota path escapes quotas root")
        folder.mkdir(parents=True, exist_ok=True)
        return folder / f"{day}.json"

    def _load(self, path: Path) -> dict[str, int]:
        if not path.exists():
            return {"upload_count": 0, "bytes_used": 0}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            if self._fail_closed:
                raise RuntimeError(f"Upload quota store corrupt or unreadable: {path}") from exc
            return {"upload_count": 0, "bytes_used": 0}
        return {
            "upload_count": int(data.get("upload_count") or 0),
            "bytes_used": int(data.get("bytes_used") or 0),
        }

    def _atomic_write(self, path: Path, data: dict[str, int]) -> None:
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(str(tmp), str(path))

    def _with_exclusive_lock(self, path: Path, fn: Callable[[], _T]) -> _T:
        lock_path = path.with_suffix(path.suffix + ".lock")
        for _ in range(_LOCK_ATTEMPTS):
            try:
                fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                try:
                    os.write(fd, b"1")
                finally:
                    os.close(fd)
                try:
                    return fn()
                finally:
                    lock_path.unlink(missing_ok=True)
            except FileExistsError:
                try:
                    age = time.time() - lock_path.stat().st_mtime
                except OSError:
                    age = 0.0
                if age >= _LOCK_STALE_S:
                    lock_path.unlink(missing_ok=True)
                    continue
                time.sleep(_LOCK_SLEEP_S)
        raise RuntimeError(f"Could not acquire upload-quota lock for {path.name}")

    def snapshot(self, tenant_id: str) -> QuotaSnapshot:
        day = self._day()
        data = self._load(self._path(tenant_id, day))
        return QuotaSnapshot(
            tenant_id=tenant_id or "anonymous",
            day=day,
            upload_count=data["upload_count"],
            bytes_used=data["bytes_used"],
            max_uploads=self._max_uploads,
            max_bytes=self._max_bytes,
        )

    def assert_can_accept(self, tenant_id: str, *, size_bytes: int) -> None:
        """Check quotas without mutating (prefer ``reserve`` for check+write)."""

        snap = self.snapshot(tenant_id)
        self._raise_if_exceeded(snap, size_bytes=size_bytes)

    def _raise_if_exceeded(self, snap: QuotaSnapshot, *, size_bytes: int) -> None:
        if self._max_uploads is not None and snap.upload_count + 1 > self._max_uploads:
            raise UploadQuotaExceeded(
                "Tenant upload count quota exceeded "
                f"({snap.upload_count + 1} > {self._max_uploads}/day)"
            )
        if self._max_bytes is not None and snap.bytes_used + size_bytes > self._max_bytes:
            raise UploadQuotaExceeded(
                f"Tenant upload bytes quota exceeded "
                f"({snap.bytes_used + size_bytes} > {self._max_bytes}/day)"
            )

    def record(self, tenant_id: str, *, size_bytes: int) -> QuotaSnapshot:
        day = self._day()
        path = self._path(tenant_id, day)

        def _mutate() -> QuotaSnapshot:
            data = self._load(path)
            data["upload_count"] = int(data["upload_count"]) + 1
            data["bytes_used"] = int(data["bytes_used"]) + max(0, int(size_bytes))
            self._atomic_write(path, data)
            return QuotaSnapshot(
                tenant_id=tenant_id or "anonymous",
                day=day,
                upload_count=data["upload_count"],
                bytes_used=data["bytes_used"],
                max_uploads=self._max_uploads,
                max_bytes=self._max_bytes,
            )

        return self._with_exclusive_lock(path, _mutate)

    def _hold_path(self, tenant_id: str, hold_id: str) -> Path:
        from aerobim.core.security.path_jail import PathJailError, safe_storage_token

        folder = self._path(tenant_id, self._day()).parent / "holds"
        folder.mkdir(parents=True, exist_ok=True)
        try:
            token = safe_storage_token(hold_id)
        except PathJailError as exc:
            raise UploadQuotaExceeded(f"Invalid quota hold id: {exc}") from exc
        return folder / f"{token}.json"

    def _write_hold(
        self,
        tenant_id: str,
        hold_id: str,
        *,
        size_bytes: int,
        count: int,
        day: str,
    ) -> None:
        path = self._hold_path(tenant_id, hold_id)
        payload = {
            "tenant_id": tenant_id or "anonymous",
            "hold_id": hold_id,
            "day": day,
            "size_bytes": max(0, int(size_bytes)),
            "count": max(0, int(count)),
            "created_at": time.time(),
        }
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        os.replace(str(tmp), str(path))

    def clear_hold(self, tenant_id: str, hold_id: str) -> None:
        """Drop the crash marker after a finished or rolled-back upload."""
        try:
            self._hold_path(tenant_id, hold_id).unlink(missing_ok=True)
        except UploadQuotaExceeded:
            return

    def reconcile_stale_holds_throttled(self, *, max_age_seconds: float = 3600.0) -> int:
        """FS-scan reconcile at most once per ``_reconcile_min_interval_s`` (F-06)."""

        now = time.monotonic()
        if now - self._last_reconcile_mono < self._reconcile_min_interval_s:
            return 0
        released = self.reconcile_stale_holds(max_age_seconds=max_age_seconds)
        self._last_reconcile_mono = now
        return released

    def release_hold(self, tenant_id: str, hold_id: str) -> bool:
        """Idempotent rollback: release reserved bytes iff the hold marker still exists."""

        try:
            path = self._hold_path(tenant_id, hold_id)
        except UploadQuotaExceeded:
            return False
        if not path.is_file():
            return False
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            path.unlink(missing_ok=True)
            return False
        size_bytes = int(payload.get("size_bytes") or 0)
        count = int(payload.get("count") or 1)
        self.release(tenant_id, size_bytes=size_bytes, count=count)
        path.unlink(missing_ok=True)
        return True

    def reconcile_stale_holds(self, *, max_age_seconds: float = 3600.0) -> int:
        """Release counters for holds left behind after a process crash."""
        if max_age_seconds < 0:
            raise ValueError("max_age_seconds must be non-negative")
        if not self._root.exists():
            return 0
        now = time.time()
        released = 0
        for hold in self._root.glob("*/holds/*.json"):
            try:
                payload = json.loads(hold.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            created = float(payload.get("created_at") or 0.0)
            if created <= 0.0 or now - created < max_age_seconds:
                continue
            tenant = tenant_id_or_empty(payload.get("tenant_id"))
            size_bytes = int(payload.get("size_bytes") or 0)
            count = int(payload.get("count") or 1)
            if not tenant:
                hold.unlink(missing_ok=True)
                continue
            self.release(tenant, size_bytes=size_bytes, count=count)
            hold.unlink(missing_ok=True)
            released += 1
        return released

    def reserve(
        self,
        tenant_id: str,
        *,
        size_bytes: int,
        hold_id: str | None = None,
    ) -> QuotaSnapshot:
        """Atomically check quotas and increment counters under one exclusive lock."""

        day = self._day()
        path = self._path(tenant_id, day)

        def _check_and_increment() -> QuotaSnapshot:
            data = self._load(path)
            snap = QuotaSnapshot(
                tenant_id=tenant_id or "anonymous",
                day=day,
                upload_count=data["upload_count"],
                bytes_used=data["bytes_used"],
                max_uploads=self._max_uploads,
                max_bytes=self._max_bytes,
            )
            self._raise_if_exceeded(snap, size_bytes=size_bytes)
            data["upload_count"] = int(data["upload_count"]) + 1
            data["bytes_used"] = int(data["bytes_used"]) + max(0, int(size_bytes))
            self._atomic_write(path, data)
            if hold_id:
                self._write_hold(
                    tenant_id,
                    hold_id,
                    size_bytes=size_bytes,
                    count=1,
                    day=day,
                )
            return QuotaSnapshot(
                tenant_id=tenant_id or "anonymous",
                day=day,
                upload_count=data["upload_count"],
                bytes_used=data["bytes_used"],
                max_uploads=self._max_uploads,
                max_bytes=self._max_bytes,
            )

        return self._with_exclusive_lock(path, _check_and_increment)

    def release(self, tenant_id: str, *, size_bytes: int, count: int = 1) -> QuotaSnapshot:
        """Roll back a prior ``reserve`` after a failed promote/upload (RTATOM-I11)."""

        day = self._day()
        path = self._path(tenant_id, day)
        release_count = max(0, int(count))
        release_bytes = max(0, int(size_bytes))

        def _decrement() -> QuotaSnapshot:
            data = self._load(path)
            data["upload_count"] = max(0, int(data["upload_count"]) - release_count)
            data["bytes_used"] = max(0, int(data["bytes_used"]) - release_bytes)
            self._atomic_write(path, data)
            return QuotaSnapshot(
                tenant_id=tenant_id or "anonymous",
                day=day,
                upload_count=data["upload_count"],
                bytes_used=data["bytes_used"],
                max_uploads=self._max_uploads,
                max_bytes=self._max_bytes,
            )

        return self._with_exclusive_lock(path, _decrement)


__all__ = [
    "FilesystemUploadQuotaStore",
    "QuotaSnapshot",
    "UploadQuotaExceeded",
]
