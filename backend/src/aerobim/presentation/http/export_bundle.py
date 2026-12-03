"""One review snapshot, every export format (remediation plan P1.1).

The JSON, HTML, PDF and BCF exports are four requests, and each read the
review history on its own. A decision saved between two of them left the
files telling two histories of one report. The bundle reads the report and
the review events once and renders every file from that snapshot. The
manifest names the snapshot (report id, revision, review events digest) and
carries the SHA-256 of each file, so a reader can check that the files belong
together and were not changed after export.
"""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Final

from aerobim.domain.models import ReviewEvent, ValidationReport

BUNDLE_SCHEMA_VERSION: Final = "1.0.0"
MANIFEST_NAME: Final = "manifest.json"
# Fixed entry timestamps: the archive depends on the files, not on the clock.
_ZIP_ENTRY_TIME: Final = (1980, 1, 1, 0, 0, 0)


@dataclass(frozen=True)
class BundleFile:
    name: str
    media_type: str
    content: bytes


def review_events_digest(events: Sequence[ReviewEvent]) -> str:
    """SHA-256 of the review history in store order; the empty history has one too."""

    canonical = json.dumps(
        [asdict(event) for event in events],
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def bundle_manifest(
    report: ValidationReport,
    files: Sequence[BundleFile],
    *,
    review_events: Sequence[ReviewEvent],
    locale: str,
    bcf_version: str,
) -> dict[str, object]:
    outcome = report.summary.outcome
    return {
        "schema_version": BUNDLE_SCHEMA_VERSION,
        "report_id": report.report_id,
        "revision": report.revision,
        "created_at": report.created_at,
        "outcome": outcome.value if outcome is not None else None,
        "export_locale": locale,
        "bcf_version": bcf_version,
        "review_event_count": len(review_events),
        "review_events_sha256": review_events_digest(review_events),
        "files": [
            {
                "name": item.name,
                "media_type": item.media_type,
                "bytes": len(item.content),
                "sha256": hashlib.sha256(item.content).hexdigest(),
            }
            for item in files
        ],
    }


def build_export_bundle(files: Sequence[BundleFile], manifest: dict[str, object]) -> bytes:
    """ZIP of the files and the manifest; names must be unique."""

    names = [item.name for item in files]
    if len(set(names)) != len(names) or MANIFEST_NAME in names:
        raise ValueError("bundle file names must be unique and must not be the manifest")
    manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True).encode(
        "utf-8"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in (
            *((item.name, item.content) for item in files),
            (MANIFEST_NAME, manifest_bytes),
        ):
            entry = zipfile.ZipInfo(name, date_time=_ZIP_ENTRY_TIME)
            entry.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(entry, content)
    return buffer.getvalue()


__all__ = [
    "BUNDLE_SCHEMA_VERSION",
    "MANIFEST_NAME",
    "BundleFile",
    "build_export_bundle",
    "bundle_manifest",
    "review_events_digest",
]
