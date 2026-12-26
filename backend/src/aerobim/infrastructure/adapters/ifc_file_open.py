"""Process-local IFC open helper with optional disk touch markers for SLA.

When ``AEROBIM_IFC_PARSE_CACHE_DIR`` is configured via ``configure_ifc_parse_cache``,
repeated opens of the same path+mtime+size reuse the in-memory model and write a
small marker under the cache dir (observability for package SLA). Never claims
customer ≤30 min.
"""

from __future__ import annotations

import gc
import hashlib
import json
import re
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from aerobim.domain.checkpoint import CHECKPOINT
from aerobim.domain.ifc4x3_schema_compat import rewrite_header_schema
from aerobim.domain.ifc_size_policy import (
    BAND_ANALYZE_DISK,
    SPF_RAM_MULTIPLIER_LITERATURE,
    SPF_RAM_MULTIPLIER_SOURCE,
    IfcDiskBackendError,
    analyze_cap_from_env,
    ingest_cap_from_env,
    literature_spf_rss_bytes,
    raise_if_over_analyze_cap,
)
from aerobim.domain.ifc_spatial_index import IfcSpatialIndex

_DEFAULT_MAX_CACHED_MODELS = 8
# Default 256 MiB (268435456). Comparable to bSI Validation Service 256 MB
# uncompressed .ifc — not the same unit.
_DEFAULT_MAX_BYTES_PER_CACHED_MODEL = 256 * 1024 * 1024


@dataclass
class _CacheEntry:
    model: Any
    refs: int = 0


_lock = threading.Lock()
_memory: OrderedDict[tuple[str, int, int], _CacheEntry] = OrderedDict()
_index_memory: dict[tuple[str, int, int], IfcSpatialIndex] = {}
_inflight: dict[tuple[str, int, int], threading.Event] = {}
_cache_dir: Path | None = None
_max_cached_models = _DEFAULT_MAX_CACHED_MODELS
_stats: dict[str, int] = {
    "opens": 0,
    "hits": 0,
    "misses": 0,
    "indexes_built": 0,
    "evictions": 0,
    "rocksdb_converts": 0,
}


@dataclass(frozen=True)
class IfcParseSession:
    """Cached IFC model + spatial index for deterministic_validation hot path."""

    model: Any
    spatial_index: IfcSpatialIndex
    cache_hit: bool
    ifc_path: Path
    cache_key: tuple[str, int, int] | None = None
    _closed: list[bool] = field(default_factory=lambda: [False], compare=False, repr=False)

    def close(self) -> None:
        if self._closed[0]:
            return
        self._closed[0] = True
        if self.cache_key is not None:
            release_cached_model(self.cache_key)

    def __enter__(self) -> IfcParseSession:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


def configure_ifc_parse_cache(
    cache_dir: str | Path | None,
    *,
    max_models: int | None = None,
) -> None:
    """Wire from bootstrap when Settings.ifc_parse_cache_dir is set."""

    global _cache_dir, _max_cached_models
    with _lock:
        if max_models is not None:
            _max_cached_models = max(1, int(max_models))
        if cache_dir is None or str(cache_dir).strip() == "":
            _cache_dir = None
            return
        path = Path(cache_dir)
        path.mkdir(parents=True, exist_ok=True)
        _cache_dir = path


def reset_ifc_parse_cache_for_tests() -> None:
    """Clear memory + config (unit tests only)."""

    global _cache_dir, _max_cached_models
    with _lock:
        for cached in list(_memory.values()):
            close_ifc_model(cached.model)
        _memory.clear()
        _index_memory.clear()
        _inflight.clear()
        _cache_dir = None
        _max_cached_models = _DEFAULT_MAX_CACHED_MODELS
        for key in _stats:
            _stats[key] = 0
    gc.collect()


def ifc_parse_cache_stats() -> dict[str, int]:
    """Process-local cache counters for profiling — not customer SLA evidence."""

    with _lock:
        return dict(_stats)


def ifc_cache_ram_ceiling_bytes(
    *,
    max_models: int | None = None,
    max_bytes_per_model: int | None = None,
) -> int:
    """Process-local LRU ceiling: max_models × max accepted IFC bytes.

    Not federated-pack RSS, not VM sizing, not customer SLA (RT16-RAM-01).
    """

    models = _DEFAULT_MAX_CACHED_MODELS if max_models is None else max(1, int(max_models))
    per = (
        _DEFAULT_MAX_BYTES_PER_CACHED_MODEL
        if max_bytes_per_model is None
        else max(0, int(max_bytes_per_model))
    )
    return models * per


def ifc_cache_ram_ceiling_payload(
    *,
    max_models: int | None = None,
    max_bytes_per_model: int | None = None,
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Honest ceiling record. ``measured_rss_delta_bytes`` stays null until measured."""

    models = _DEFAULT_MAX_CACHED_MODELS if max_models is None else max(1, int(max_models))
    per = (
        _DEFAULT_MAX_BYTES_PER_CACHED_MODEL
        if max_bytes_per_model is None
        else max(0, int(max_bytes_per_model))
    )
    ceiling = ifc_cache_ram_ceiling_bytes(max_models=models, max_bytes_per_model=per)
    return {
        "schema_version": "1.0.0",
        "artifact_type": "ifc_cache_ram_ceiling",
        "generated_at": generated_at,
        "claim_boundary": (
            "Process-local LRU ceiling (max_cached_models × max_ifc_bytes). "
            "Not federated-pack RSS, not VM sizing, not customer SLA. "
            "closes_rt003=false."
        ),
        "max_cached_models": models,
        "max_bytes_per_model": per,
        "ceiling_bytes": ceiling,
        "ceiling_gib": ceiling / (1024**3),
        "measured_rss_delta_bytes": None,
        "representative_scale": False,
        "spf_ram_multiplier_literature": SPF_RAM_MULTIPLIER_LITERATURE,
        "spf_ram_multiplier_source": SPF_RAM_MULTIPLIER_SOURCE,
        "literature_rss_ceiling_bytes": literature_spf_rss_bytes(ceiling),
        "literature_rss_not_measured": True,
        "closes_rt003": False,
        "checkpoint": CHECKPOINT,
    }


def close_ifc_model(model: Any) -> None:
    """Release RocksDB/SPF handles so Windows can delete the store directory."""

    storage = getattr(model, "storage", None)
    for obj in (storage, model):
        if obj is None:
            continue
        closer = getattr(obj, "close", None)
        if callable(closer):
            try:
                closer()
            except Exception:  # noqa: S110 — best-effort handle release
                pass


def _evict_overflow_locked() -> None:
    """Close unreferenced LRU entries only. Pinned (refs>0) models stay open."""

    pinned: list[tuple[tuple[str, int, int], _CacheEntry]] = []
    while len(_memory) > _max_cached_models:
        old_key, entry = _memory.popitem(last=False)
        if entry.refs > 0:
            pinned.append((old_key, entry))
            continue
        _index_memory.pop(old_key, None)
        close_ifc_model(entry.model)
        _stats["evictions"] += 1
    for key, entry in pinned:
        _memory[key] = entry
        _memory.move_to_end(key)


def release_cached_model(key: tuple[str, int, int]) -> None:
    with _lock:
        entry = _memory.get(key)
        if entry is None:
            return
        entry.refs = max(0, entry.refs - 1)


def open_ifc_session(ifc_path: Path) -> IfcParseSession:
    """Open IFC with memoized model and spatial index. Call ``close()`` when done."""

    resolved = ifc_path.resolve()
    stat = resolved.stat()
    key = (str(resolved), int(stat.st_mtime_ns), int(stat.st_size))
    with _lock:
        model_cache_hit = key in _memory
        cached_index = _index_memory.get(key)
    model = open_ifc_model(ifc_path, pin=True)
    try:
        with _lock:
            cached_index = _index_memory.get(key)
        if cached_index is None:
            dense = getattr(model, "storage", None) is None
            cached_index = IfcSpatialIndex.from_model(model, dense=dense)
            with _lock:
                _index_memory[key] = cached_index
                _stats["indexes_built"] += 1
        return IfcParseSession(
            model=model,
            spatial_index=cached_index,
            cache_hit=model_cache_hit,
            ifc_path=resolved,
            cache_key=key,
        )
    except Exception:
        release_cached_model(key)
        raise


def ifc_engine_path(ifc_path: Path) -> Path:
    """Path IfcOpenShell/IfcClash should open: SPF file or RocksDB directory.

    Opens (and caches) the model first so convert has already run.
    """

    resolved = ifc_path.resolve()
    model = open_ifc_model(resolved)
    if getattr(model, "storage", None) is None:
        return resolved
    stat = resolved.stat()
    return _rdb_cache_dir(resolved, int(stat.st_mtime_ns), int(stat.st_size))


def rocksdb_backend_available() -> bool:
    """True when this IfcOpenShell build can convert SPF to RocksDB."""

    try:
        import ifcopenshell
    except ModuleNotFoundError:
        return False
    convert = getattr(ifcopenshell, "convert_path_to_rocksdb", None)
    return callable(convert)


def _rdb_cache_dir(ifc_path: Path, mtime_ns: int, size: int) -> Path:
    digest = hashlib.sha256(f"{ifc_path.resolve()}|{mtime_ns}|{size}".encode()).hexdigest()[:16]
    root = _cache_dir if _cache_dir is not None else (ifc_path.parent / ".aerobim-ifc-rdb")
    return Path(root) / digest


_HEADER_SCAN_BYTES = 64 * 1024


# Headroom on top of the copy itself so the temp volume is not filled to 0.
_TEMP_COPY_HEADROOM_BYTES = 64 * 1024 * 1024


class IfcTempSpaceError(OSError):
    """Not enough free space in the temp dir for the IFC4X3_ADD2 header copy."""


def _ensure_temp_space(temp_dir: Path, needed: int) -> None:
    import shutil

    free = shutil.disk_usage(temp_dir).free
    if free < needed:
        mib = 1024 * 1024
        raise IfcTempSpaceError(
            f"not enough free disk space in {temp_dir} to open a pre-final IFC4x3 "
            f"file as IFC4X3_ADD2: need {needed // mib} MiB (file + "
            f"{_TEMP_COPY_HEADROOM_BYTES // mib} MiB headroom), free {free // mib} MiB. "
            "Free space, point TMPDIR at a larger volume, or re-export the file "
            "as IFC4X3_ADD2."
        )


def _pre_final_rewrite_copy(ifc_path: Path) -> Path | None:
    """Temp copy whose FILE_SCHEMA says IFC4X3_ADD2, or None if not pre-final IFC4x3.

    Checks free space first and never leaves a partial copy behind: any error
    while writing removes the temp file before re-raising. Callers own the
    returned file and must unlink it in ``finally``.
    """
    import shutil
    import tempfile

    with ifc_path.open("rb") as src:
        head = src.read(_HEADER_SCAN_BYTES)
        cut = head.find(b"ENDSEC;")
        header = head if cut < 0 else head[: cut + len(b"ENDSEC;")]
        rewritten, original = rewrite_header_schema(header)
        if original is None:
            return None
        temp_dir = Path(tempfile.gettempdir())
        _ensure_temp_space(temp_dir, ifc_path.stat().st_size + _TEMP_COPY_HEADROOM_BYTES)
        fd, name = tempfile.mkstemp(prefix="aerobim-ifc4x3-", suffix=".ifc", dir=temp_dir)
        copy = Path(name)
        try:
            with open(fd, "wb") as dst:
                dst.write(rewritten)
                dst.write(head[len(header) :])
                shutil.copyfileobj(src, dst, 1024 * 1024)
        except BaseException:
            copy.unlink(missing_ok=True)
            raise
    return copy


class IfcTruncatedError(ValueError):
    """The STEP file ends before its closing line: part of the model is missing."""


_SPF_START = b"ISO-10303-21;"
_SPF_END = b"END-ISO-10303-21"
_SPF_TAIL_BYTES = 64 * 1024


def _raise_if_truncated(ifc_path: Path) -> None:
    """Refuse a STEP file that was cut off.

    ifcopenshell opens what is left of it without an error, so a half of the
    building would be checked as the whole. Files that are not STEP text are
    left to the parser.
    """

    with ifc_path.open("rb") as handle:
        if _SPF_START not in handle.read(4096):
            return
        handle.seek(0, 2)
        handle.seek(max(0, handle.tell() - _SPF_TAIL_BYTES))
        if _SPF_END not in handle.read():
            raise IfcTruncatedError(f"{ifc_path.name} ends before END-ISO-10303-21: it was cut off")


class IfcPreFinalSchemaError(ValueError):
    """Pre-final IFC4x3 file did not read cleanly against IFC4X3_ADD2."""


_SPF_INSTANCE_RE = re.compile(rb"^\s*#\d+\s*=", re.MULTILINE)


def _count_spf_instances(path: Path) -> int:
    count = 0
    tail = b""
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            block = tail + chunk
            cut = block.rfind(b"\n") + 1
            count += len(_SPF_INSTANCE_RE.findall(block[:cut]))
            tail = block[cut:]
    return count + len(_SPF_INSTANCE_RE.findall(tail))


def _open_spf_compat(ifc_path: Path, ifcopenshell: Any) -> Any:
    """``ifcopenshell.open`` that maps pre-final IFC4x3 headers to IFC4X3_ADD2.

    Only retried on the kernel's schema error. The kernel silently skips
    instances whose entity is unknown to ADD2, so the retry is accepted only
    if every SPF instance was read; otherwise it is a genuine rejection.
    """
    try:
        return ifcopenshell.open(str(ifc_path))
    except ifcopenshell.SchemaError:
        copy = _pre_final_rewrite_copy(ifc_path)
        if copy is None:
            raise
        try:
            model = ifcopenshell.open(str(copy))
            expected = _count_spf_instances(copy)
        finally:
            copy.unlink(missing_ok=True)
        read = sum(1 for _ in model)
        if read != expected:
            close_ifc_model(model)
            raise IfcPreFinalSchemaError(
                f"pre-final IFC4x3 file read against IFC4X3_ADD2 lost instances: "
                f"{read} of {expected} read; re-export as IFC4X3_ADD2"
            ) from None
        return model


def open_ifc_file(ifc_path: Path | str) -> Any:
    """The one sanctioned way to open an IFC file outside the cached hot path.

    Uncached SPF open with the pre-final IFC4x3 → IFC4X3_ADD2 fallback and the
    lost-instance check. Every other module must call this (or
    ``open_ifc_model`` / ``open_ifc_session``) instead of ``ifcopenshell.open``;
    ``tests/test_no_direct_ifcopenshell_open.py`` enforces it.
    """

    try:
        import ifcopenshell
    except ModuleNotFoundError as exc:
        raise RuntimeError("ifcopenshell is required to open IFC models") from exc
    _raise_if_truncated(Path(ifc_path))
    return _open_spf_compat(Path(ifc_path), ifcopenshell)


class IfcRocksDbReconcileError(IfcDiskBackendError):
    """RocksDB store does not hold every SPF instance of the source file."""

    def __init__(self, *, spf_instances: int, rocksdb_instances: int) -> None:
        super().__init__()
        self.spf_instances = spf_instances
        self.rocksdb_instances = rocksdb_instances
        self.args = (
            f"RocksDB conversion lost instances: {rocksdb_instances} of "
            f"{spf_instances} SPF instances present; store discarded",
        )


def _rdb_reconcile_marker(rdb: Path) -> Path:
    return rdb.with_name(rdb.name + ".reconcile.json")


def _rdb_ready(path: Path) -> bool:
    """Store exists and was reconciled against its source when it was built."""

    if not (path.is_dir() and (path / "CURRENT").is_file()):
        return False
    try:
        marker = json.loads(_rdb_reconcile_marker(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return bool(marker.get("reconciled")) and (
        marker.get("spf_instances") == marker.get("rocksdb_instances")
    )


def _discard_rdb(rdb: Path) -> None:
    import shutil

    shutil.rmtree(rdb, ignore_errors=True)
    _rdb_reconcile_marker(rdb).unlink(missing_ok=True)


def _reconcile_rdb(rdb: Path, ifcopenshell: Any, spf_instances: int) -> None:
    """Open the fresh store and compare its instance count with the SPF source.

    The converter (like the SPF parser) can skip instances it cannot map; a
    store that silently dropped entities must never be analysed.
    """

    model = ifcopenshell.open(str(rdb))
    try:
        rocksdb_instances = sum(1 for _ in model)
    finally:
        close_ifc_model(model)
        del model
        gc.collect()
    if rocksdb_instances != spf_instances:
        raise IfcRocksDbReconcileError(
            spf_instances=spf_instances, rocksdb_instances=rocksdb_instances
        )
    _rdb_reconcile_marker(rdb).write_text(
        json.dumps(
            {
                "reconciled": True,
                "spf_instances": spf_instances,
                "rocksdb_instances": rocksdb_instances,
                "reconciled_at": datetime.now(UTC).isoformat(),
            }
        )
        + "\n",
        encoding="utf-8",
    )


def _open_rocksdb(ifc_path: Path, ifcopenshell: Any, mtime_ns: int, size: int) -> Any:
    if not rocksdb_backend_available():
        raise IfcDiskBackendError()
    rdb = _rdb_cache_dir(ifc_path, mtime_ns, size)
    if not _rdb_ready(rdb):
        _discard_rdb(rdb)
        rdb.parent.mkdir(parents=True, exist_ok=True)
        copy: Path | None = None
        try:
            copy = _pre_final_rewrite_copy(ifc_path)
            source = copy or ifc_path
            spf_instances = _count_spf_instances(source)
            ifcopenshell.convert_path_to_rocksdb(str(source), str(rdb))
            _reconcile_rdb(rdb, ifcopenshell, spf_instances)
        except IfcRocksDbReconcileError:
            _discard_rdb(rdb)
            raise
        except IfcTempSpaceError:
            raise
        except Exception as exc:
            _discard_rdb(rdb)
            raise IfcDiskBackendError() from exc
        finally:
            if copy is not None:
                copy.unlink(missing_ok=True)
        with _lock:
            _stats["rocksdb_converts"] += 1
        if not _rdb_ready(rdb):
            raise IfcDiskBackendError()
    try:
        return ifcopenshell.open(str(rdb))
    except Exception as exc:
        raise IfcDiskBackendError() from exc


def open_ifc_model(ifc_path: Path, *, pin: bool = False) -> Any:
    """Open IFC via ifcopenshell with process-local memoization.

    SPF in-memory open stays at ``AEROBIM_MAX_IFC_BYTES`` (default 256 MiB).
    Larger files up to the model ingest envelope use RocksDB. Never SPF-opens
    a file over the in-memory cap.
    """

    try:
        import ifcopenshell

    except ModuleNotFoundError as exc:
        raise RuntimeError("ifcopenshell is required to open IFC models") from exc

    resolved = ifc_path.resolve()
    if not resolved.exists():
        raise FileNotFoundError(resolved)
    stat = resolved.stat()
    decision = raise_if_over_analyze_cap(
        int(stat.st_size),
        analyze_cap_bytes=analyze_cap_from_env(),
        ingest_cap_bytes=ingest_cap_from_env(),
    )
    key = (str(resolved), int(stat.st_mtime_ns), int(stat.st_size))
    wait_event: threading.Event | None = None
    we_open = False
    with _lock:
        cached = _memory.get(key)
        if cached is not None:
            _memory.move_to_end(key)
            if pin:
                cached.refs += 1
            _touch_marker(resolved, hit=True)
            _stats["opens"] += 1
            _stats["hits"] += 1
            return cached.model
        inflight = _inflight.get(key)
        if inflight is None:
            wait_event = threading.Event()
            _inflight[key] = wait_event
            we_open = True
        else:
            wait_event = inflight
        _stats["opens"] += 1
        if we_open:
            _stats["misses"] += 1
    if not we_open:
        wait_event.wait()
        with _lock:
            cached = _memory.get(key)
            if cached is not None:
                if pin:
                    cached.refs += 1
                _memory.move_to_end(key)
                _touch_marker(resolved, hit=True)
                _stats["hits"] += 1
                return cached.model
        raise RuntimeError(f"IFC cache single-flight failed for {resolved}")
    try:
        _raise_if_truncated(resolved)
        if decision.band == BAND_ANALYZE_DISK:
            model = _open_rocksdb(resolved, ifcopenshell, int(stat.st_mtime_ns), int(stat.st_size))
        else:
            model = _open_spf_compat(resolved, ifcopenshell)
        with _lock:
            existing = _memory.get(key)
            if existing is not None:
                close_ifc_model(model)
                if pin:
                    existing.refs += 1
                _memory.move_to_end(key)
                return existing.model
            _memory[key] = _CacheEntry(model=model, refs=1 if pin else 0)
            _memory.move_to_end(key)
            _evict_overflow_locked()
            _touch_marker(resolved, hit=False)
        return model
    finally:
        with _lock:
            event = _inflight.pop(key, None)
            if event is not None:
                event.set()


def _touch_marker(ifc_path: Path, *, hit: bool) -> None:
    if _cache_dir is None:
        return
    digest = hashlib.sha256(str(ifc_path).encode("utf-8")).hexdigest()[:16]
    marker = _cache_dir / f"{digest}.json"
    payload = {
        "path_digest": digest,
        "name": ifc_path.name,
        "cache_hit": hit,
        "touched_at": datetime.now(UTC).isoformat(),
        "claim_boundary": "NFR observability only — not customer SLA evidence",
    }
    marker.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
