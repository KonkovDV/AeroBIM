from __future__ import annotations

import json
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Lock
from uuid import uuid4

from aerobim.core.security.tenant_id import (
    normalize_tenant_id,
    same_tenant,
    same_tenant_scope,
    tenant_id_or_empty,
)
from aerobim.domain.analyze_job_idempotency import (
    JobConcurrencyLimitError,
    job_from_stored_mapping,
)
from aerobim.domain.job_transitions import abandoned_without_report, can_transition
from aerobim.domain.models import AnalyzeProjectPackageJob, JobStatus

_DEFAULT_LEASE_SECONDS = 120
_MAX_RETRIES_BEFORE_DEAD_LETTER = 3
_DEFAULT_QUEUED_TTL_SECONDS = 600


def _now() -> datetime:
    return datetime.now(tz=UTC)


def _now_iso() -> str:
    return _now().isoformat()


def _parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


class InMemoryAnalyzeProjectPackageJobStore:
    def __init__(
        self,
        snapshot_path: Path | None = None,
        *,
        lease_seconds: int = _DEFAULT_LEASE_SECONDS,
        max_retries: int = _MAX_RETRIES_BEFORE_DEAD_LETTER,
        queued_ttl_seconds: int = _DEFAULT_QUEUED_TTL_SECONDS,
    ) -> None:
        self._jobs: dict[str, AnalyzeProjectPackageJob] = {}
        self._lock = Lock()
        self._snapshot_path = snapshot_path
        self._lease_seconds = lease_seconds
        self._max_retries = max_retries
        self._queued_ttl_seconds = queued_ttl_seconds
        self._load_snapshot()

    def _load_snapshot(self) -> None:
        if self._snapshot_path is None or not self._snapshot_path.exists():
            return
        try:
            payload = json.loads(self._snapshot_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            raise RuntimeError(
                f"Corrupt analyze-job snapshot at {self._snapshot_path}: {exc}"
            ) from exc

        if not isinstance(payload, list):
            raise RuntimeError(
                f"Corrupt analyze-job snapshot at {self._snapshot_path}: expected a JSON list"
            )

        for item in payload:
            if not isinstance(item, dict):
                continue
            try:
                job = job_from_stored_mapping(item)
            except (KeyError, ValueError, TypeError):
                continue
            if job.status in {JobStatus.QUEUED, JobStatus.RUNNING}:
                job = replace(
                    job,
                    status=JobStatus.FAILED,
                    completed_at=_now_iso(),
                    error_message="Interrupted by process restart; resubmit the job",
                    lease_expires_at=None,
                )
            self._jobs[job.job_id] = job
        if self._jobs:
            self._persist_snapshot()

    def _persist_snapshot(self) -> None:
        if self._snapshot_path is None:
            return
        import os
        import tempfile

        self._snapshot_path.parent.mkdir(parents=True, exist_ok=True)
        payload: list[dict[str, object]] = []
        for job in self._jobs.values():
            serialized = asdict(job)
            serialized["status"] = job.status.value
            payload.append(serialized)
        encoded = json.dumps(payload, ensure_ascii=False, indent=2)
        fd, tmp_name = tempfile.mkstemp(
            dir=str(self._snapshot_path.parent),
            prefix=f".{self._snapshot_path.name}.",
            suffix=".tmp",
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(encoded)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, self._snapshot_path)
        except Exception:
            Path(tmp_name).unlink(missing_ok=True)
            raise

    def create(
        self,
        job: AnalyzeProjectPackageJob,
        *,
        max_concurrent_per_tenant: int | None = None,
    ) -> str:
        with self._lock:
            if job.idempotency_key:
                existing = self._find_by_idempotency_key_unlocked(
                    job.idempotency_key,
                    tenant_id=job.tenant_id,
                )
                if existing is not None:
                    return existing.job_id
            if max_concurrent_per_tenant is not None and max_concurrent_per_tenant > 0:
                tenant = tenant_id_or_empty(job.tenant_id)
                if not tenant:
                    raise JobConcurrencyLimitError(
                        "Analyze job concurrency limit requires a bound tenant_id "
                        f"(limit {max_concurrent_per_tenant})"
                    )
                self._reclaim_stale_unlocked(_now())
                active = sum(
                    1
                    for item in self._jobs.values()
                    if item.status in {JobStatus.QUEUED, JobStatus.RUNNING}
                    and same_tenant(item.tenant_id, tenant)
                )
                if active >= max_concurrent_per_tenant:
                    raise JobConcurrencyLimitError(
                        f"Tenant {tenant!r} has {active} active analyze jobs "
                        f"(limit {max_concurrent_per_tenant})"
                    )
            self._jobs[job.job_id] = job
            self._persist_snapshot()
        return job.job_id

    def get(self, job_id: str) -> AnalyzeProjectPackageJob | None:
        with self._lock:
            return self._jobs.get(job_id)

    def get_by_idempotency_key(
        self,
        idempotency_key: str,
        *,
        tenant_id: str | None = None,
    ) -> AnalyzeProjectPackageJob | None:
        with self._lock:
            return self._find_by_idempotency_key_unlocked(
                idempotency_key,
                tenant_id=tenant_id,
            )

    def count_active_for_tenant(self, tenant_id: str) -> int:
        wanted = normalize_tenant_id(tenant_id)
        if wanted is None:
            return 0
        with self._lock:
            self._reclaim_stale_unlocked(_now())
            return sum(
                1
                for job in self._jobs.values()
                if job.status in {JobStatus.QUEUED, JobStatus.RUNNING}
                and same_tenant(job.tenant_id, wanted)
            )

    def _find_by_idempotency_key_unlocked(
        self,
        idempotency_key: str,
        *,
        tenant_id: str | None = None,
    ) -> AnalyzeProjectPackageJob | None:
        for job in self._jobs.values():
            if job.idempotency_key != idempotency_key:
                continue
            if same_tenant_scope(job.tenant_id, tenant_id):
                return job
        return None

    def mark_running(
        self, job_id: str, *, owner: str | None = None
    ) -> AnalyzeProjectPackageJob | None:
        owner_token = (owner or uuid4().hex).strip() or uuid4().hex
        lease_until = (_now() + timedelta(seconds=self._lease_seconds)).isoformat()
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or job.status is not JobStatus.QUEUED:
                return None
            return self._update_unlocked(
                job_id,
                status=JobStatus.RUNNING,
                started_at=_now_iso(),
                heartbeat_at=_now_iso(),
                lease_expires_at=lease_until,
                stage_progress="running",
                lease_owner=owner_token,
            )

    def mark_succeeded(
        self, job_id: str, report_id: str, *, owner: str | None = None
    ) -> AnalyzeProjectPackageJob | None:
        return self._update(
            job_id,
            status=JobStatus.SUCCEEDED,
            report_id=report_id,
            completed_at=_now_iso(),
            error_message=None,
            lease_expires_at=None,
            stage_progress="succeeded",
            require_owner=owner,
        )

    def mark_failed(
        self, job_id: str, error_message: str, *, owner: str | None = None
    ) -> AnalyzeProjectPackageJob | None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return None
            if owner and job.lease_owner and job.lease_owner != owner:
                return None
            retries = job.retry_count + 1
            if retries > self._max_retries and can_transition(job.status, JobStatus.DEAD_LETTER):
                return self._update_unlocked(
                    job_id,
                    status=JobStatus.DEAD_LETTER,
                    completed_at=_now_iso(),
                    error_message=error_message,
                    retry_count=retries,
                    lease_expires_at=None,
                    stage_progress="dead_letter",
                    lease_owner=None,
                )
            if not can_transition(job.status, JobStatus.FAILED):
                return None
            return self._update_unlocked(
                job_id,
                status=JobStatus.FAILED,
                completed_at=_now_iso(),
                error_message=error_message,
                retry_count=retries,
                lease_expires_at=None,
                stage_progress="failed",
                lease_owner=None,
            )

    def heartbeat(
        self, job_id: str, *, lease_seconds: int = 120, owner: str | None = None
    ) -> AnalyzeProjectPackageJob | None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or job.status is not JobStatus.RUNNING:
                return None
            if owner and job.lease_owner and job.lease_owner != owner:
                return None
            if job.cancel_requested:
                return self._update_unlocked(
                    job_id,
                    status=JobStatus.CANCELLED,
                    completed_at=_now_iso(),
                    error_message="Cancelled by request",
                    lease_expires_at=None,
                    stage_progress="cancelled",
                    lease_owner=None,
                )
            lease_until = (_now() + timedelta(seconds=lease_seconds)).isoformat()
            return self._update_unlocked(
                job_id,
                status=JobStatus.RUNNING,
                heartbeat_at=_now_iso(),
                lease_expires_at=lease_until,
            )

    def request_cancel(self, job_id: str) -> AnalyzeProjectPackageJob | None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return None
            if job.status is JobStatus.QUEUED and can_transition(job.status, JobStatus.CANCELLED):
                return self._update_unlocked(
                    job_id,
                    status=JobStatus.CANCELLED,
                    completed_at=_now_iso(),
                    error_message="Cancelled before start",
                    cancel_requested=True,
                    stage_progress="cancelled",
                )
            if job.status is JobStatus.RUNNING:
                updated = replace(job, cancel_requested=True, stage_progress="cancel_requested")
                self._jobs[job_id] = updated
                self._persist_snapshot()
                return updated
            return job

    def mark_cancelled(
        self, job_id: str, reason: str | None = None
    ) -> AnalyzeProjectPackageJob | None:
        return self._update(
            job_id,
            status=JobStatus.CANCELLED,
            completed_at=_now_iso(),
            error_message=reason or "Cancelled",
            lease_expires_at=None,
            cancel_requested=True,
            stage_progress="cancelled",
        )

    def reclaim_stale_running(
        self, *, now_iso: str | None = None
    ) -> list[AnalyzeProjectPackageJob]:
        with self._lock:
            now = _parse_iso(now_iso) or _now()
            return self._reclaim_stale_unlocked(now)

    def requeue_failed_without_report(self, job_id: str) -> AnalyzeProjectPackageJob | None:
        with self._lock:
            return self._requeue_abandoned_unlocked(job_id)

    def requeue_abandoned_failures(self) -> list[AnalyzeProjectPackageJob]:
        with self._lock:
            requeued: list[AnalyzeProjectPackageJob] = []
            for job_id in list(self._jobs):
                updated = self._requeue_abandoned_unlocked(job_id)
                if updated is not None:
                    requeued.append(updated)
            return requeued

    def _requeue_abandoned_unlocked(self, job_id: str) -> AnalyzeProjectPackageJob | None:
        job = self._jobs.get(job_id)
        if job is None or not abandoned_without_report(job, max_retries=self._max_retries):
            return None
        updated = replace(
            job,
            status=JobStatus.QUEUED,
            started_at=None,
            completed_at=None,
            error_message=None,
            heartbeat_at=None,
            lease_expires_at=None,
            lease_owner=None,
            stage_progress="requeued",
        )
        self._jobs[job_id] = updated
        self._persist_snapshot()
        return updated

    def reclaim_stale_queued(
        self, ttl_seconds: int | None = None, *, now_iso: str | None = None
    ) -> list[AnalyzeProjectPackageJob]:
        ttl = self._queued_ttl_seconds if ttl_seconds is None else int(ttl_seconds)
        with self._lock:
            now = _parse_iso(now_iso) or _now()
            return self._reclaim_stale_queued_unlocked(now, ttl)

    def _reclaim_stale_queued_unlocked(
        self, now: datetime, ttl_seconds: int
    ) -> list[AnalyzeProjectPackageJob]:
        reclaimed: list[AnalyzeProjectPackageJob] = []
        horizon = timedelta(seconds=max(ttl_seconds, 0))
        for job_id, job in list(self._jobs.items()):
            if job.status is not JobStatus.QUEUED:
                continue
            if job.started_at:
                continue
            created = _parse_iso(job.created_at)
            if created is None or created + horizon >= now:
                continue
            updated = self._update_unlocked(
                job_id,
                status=JobStatus.FAILED,
                completed_at=now.isoformat(),
                error_message="orphaned_before_start",
                lease_expires_at=None,
                stage_progress="orphaned_before_start",
            )
            if updated is not None:
                reclaimed.append(updated)
        return reclaimed

    def _reclaim_stale_unlocked(self, now: datetime) -> list[AnalyzeProjectPackageJob]:
        reclaimed: list[AnalyzeProjectPackageJob] = []
        for job_id, job in list(self._jobs.items()):
            if job.status is not JobStatus.RUNNING:
                continue
            expires = _parse_iso(job.lease_expires_at) or _parse_iso(job.heartbeat_at)
            # No lease metadata: treat as stale after default lease from started_at.
            if expires is None:
                started = _parse_iso(job.started_at) or _parse_iso(job.created_at)
                if started is None:
                    continue
                expires = started + timedelta(seconds=self._lease_seconds)
            if expires >= now:
                continue
            retries = job.retry_count + 1
            exhausted = retries > self._max_retries
            updated = self._update_unlocked(
                job_id,
                status=JobStatus.DEAD_LETTER if exhausted else JobStatus.FAILED,
                completed_at=now.isoformat(),
                error_message=(
                    "Lease expired; retry budget exhausted"
                    if exhausted
                    else "Lease expired; job marked failed for recovery/resubmit"
                ),
                retry_count=retries,
                lease_expires_at=None,
                lease_owner=None,
                stage_progress="dead_letter" if exhausted else "lease_expired",
            )
            if updated is not None:
                reclaimed.append(updated)
        return reclaimed

    def _update(
        self,
        job_id: str,
        *,
        status: JobStatus,
        started_at: str | None = None,
        completed_at: str | None = None,
        report_id: str | None = None,
        error_message: str | None = None,
        heartbeat_at: str | None = None,
        lease_expires_at: str | None | object = ...,
        retry_count: int | None = None,
        stage_progress: str | None = None,
        cancel_requested: bool | None = None,
        require_owner: str | None = None,
        lease_owner: str | None | object = ...,
    ) -> AnalyzeProjectPackageJob | None:
        with self._lock:
            return self._update_unlocked(
                job_id,
                status=status,
                started_at=started_at,
                completed_at=completed_at,
                report_id=report_id,
                error_message=error_message,
                heartbeat_at=heartbeat_at,
                lease_expires_at=lease_expires_at,
                retry_count=retry_count,
                stage_progress=stage_progress,
                cancel_requested=cancel_requested,
                require_owner=require_owner,
                lease_owner=lease_owner,
            )

    def _update_unlocked(
        self,
        job_id: str,
        *,
        status: JobStatus,
        started_at: str | None = None,
        completed_at: str | None = None,
        report_id: str | None = None,
        error_message: str | None = None,
        heartbeat_at: str | None = None,
        lease_expires_at: str | None | object = ...,
        retry_count: int | None = None,
        stage_progress: str | None = None,
        cancel_requested: bool | None = None,
        require_owner: str | None = None,
        lease_owner: str | None | object = ...,
    ) -> AnalyzeProjectPackageJob | None:
        job = self._jobs.get(job_id)
        if job is None:
            return None
        if require_owner and job.lease_owner and job.lease_owner != require_owner:
            return None
        if job.status is not status and not can_transition(job.status, status):
            return None
        next_owner = job.lease_owner if lease_owner is ... else lease_owner
        if (
            status
            in {
                JobStatus.SUCCEEDED,
                JobStatus.FAILED,
                JobStatus.CANCELLED,
                JobStatus.DEAD_LETTER,
            }
            and lease_owner is ...
        ):
            next_owner = None
        updated = replace(
            job,
            status=status,
            started_at=started_at if started_at is not None else job.started_at,
            completed_at=completed_at if completed_at is not None else job.completed_at,
            report_id=report_id if report_id is not None else job.report_id,
            error_message=error_message if error_message is not None else job.error_message,
            heartbeat_at=heartbeat_at if heartbeat_at is not None else job.heartbeat_at,
            lease_expires_at=(
                job.lease_expires_at if lease_expires_at is ... else lease_expires_at  # type: ignore[arg-type]
            ),
            retry_count=retry_count if retry_count is not None else job.retry_count,
            stage_progress=stage_progress if stage_progress is not None else job.stage_progress,
            cancel_requested=(
                cancel_requested if cancel_requested is not None else job.cancel_requested
            ),
            lease_owner=next_owner,  # type: ignore[arg-type]
        )
        self._jobs[job_id] = updated
        self._persist_snapshot()
        return updated
