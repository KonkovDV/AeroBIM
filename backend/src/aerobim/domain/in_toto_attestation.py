"""Canonical in-toto Statement v1 receipt for AeroBIM evidence bundles.

Emits and independently verifies an unsigned digest receipt conforming to
``https://in-toto.io/Statement/v1`` so any third party can recompute every
artifact SHA-256 offline and detect tampering, missing subjects, path
traversal, or predicate drift against the reproducibility hash.

Claim boundary: tamper-evidence only (no cryptographic signature / CA trust
chain). Signing requires an external key custody flow (e.g. sigstore/cosign).
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Final

IN_TOTO_STATEMENT_TYPE: Final = "https://in-toto.io/Statement/v1"
AEROBIM_EVIDENCE_PREDICATE_TYPE: Final = "https://aerobim.dev/attestation/validation-evidence/v1"
_SHA256_RE: Final = re.compile(r"^[0-9a-f]{64}$")


def _validate_subject_name(name: str) -> str:
    cleaned = name.strip()
    if (
        not cleaned
        or cleaned != name
        or "/" in cleaned
        or "\\" in cleaned
        or ".." in cleaned
        or cleaned in {".", ".."}
    ):
        raise ValueError(f"unsafe in-toto subject name: {name!r}")
    return cleaned


def _validate_sha256(value: str, *, field_name: str) -> str:
    normalized = value.strip().lower()
    if not _SHA256_RE.match(normalized):
        raise ValueError(f"{field_name} must be a 64-hex SHA-256 digest, got {value!r}")
    return normalized


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_in_toto_evidence_statement(
    *,
    subjects: Sequence[tuple[str, str]],
    report_id: str,
    pack_id: str,
    code_version: str,
    reproducibility_hash: str,
    summary_passed: bool,
    derived_outcome: str,
    sources_chain_sha256: str | None,
    capability_statuses: Mapping[str, str],
    claim_boundary: str,
    generated_at: str,
) -> dict[str, Any]:
    """Construct a canonical in-toto Statement v1 binding bundle artifacts."""

    if not subjects:
        raise ValueError("in-toto statement requires at least one subject")
    seen: set[str] = set()
    subject_entries: list[dict[str, Any]] = []
    for raw_name, raw_digest in sorted(subjects, key=lambda pair: pair[0]):
        name = _validate_subject_name(raw_name)
        if name in seen:
            raise ValueError(f"duplicate in-toto subject name: {name!r}")
        seen.add(name)
        digest = _validate_sha256(raw_digest, field_name=f"subject[{name}]")
        subject_entries.append({"name": name, "digest": {"sha256": digest}})

    return {
        "_type": IN_TOTO_STATEMENT_TYPE,
        "subject": subject_entries,
        "predicateType": AEROBIM_EVIDENCE_PREDICATE_TYPE,
        "predicate": {
            "report_id": report_id,
            "pack_id": pack_id,
            "code_version": code_version,
            "generated_at": generated_at,
            "reproducibility_hash": reproducibility_hash,
            "sources_chain_sha256": sources_chain_sha256,
            "verdict": {
                "summary_passed": bool(summary_passed),
                "derived_outcome": derived_outcome,
            },
            "capabilities": {str(k): str(v) for k, v in sorted(capability_statuses.items())},
            "writes_summary_passed": False,
            "signature_status": "unsigned_digest_receipt",
            "claim_boundary": claim_boundary,
        },
    }


def verify_in_toto_evidence_statement(
    statement: Mapping[str, object],
    *,
    bundle_dir: Path,
    expected_reproducibility_hash: str | None = None,
    expected_derived_outcome: str | None = None,
) -> tuple[bool, list[str]]:
    """Independently verify an in-toto Statement v1 against files in ``bundle_dir``."""

    errors: list[str] = []
    if statement.get("_type") != IN_TOTO_STATEMENT_TYPE:
        errors.append(f"in-toto _type mismatch: {statement.get('_type')!r}")
    if statement.get("predicateType") != AEROBIM_EVIDENCE_PREDICATE_TYPE:
        errors.append(f"in-toto predicateType mismatch: {statement.get('predicateType')!r}")

    raw_subjects = statement.get("subject")
    if not isinstance(raw_subjects, list) or not raw_subjects:
        errors.append("in-toto subject list missing or empty")
        raw_subjects = []

    root = bundle_dir.resolve()
    seen: set[str] = set()
    for entry in raw_subjects:
        if not isinstance(entry, Mapping):
            errors.append("in-toto subject entry must be an object")
            continue
        raw_name = entry.get("name")
        if not isinstance(raw_name, str):
            errors.append("in-toto subject name missing or non-string")
            continue
        try:
            name = _validate_subject_name(raw_name)
        except ValueError as exc:
            errors.append(str(exc))
            continue
        if name in seen:
            errors.append(f"duplicate in-toto subject name: {name!r}")
            continue
        seen.add(name)

        digest_obj = entry.get("digest")
        if not isinstance(digest_obj, Mapping) or not isinstance(digest_obj.get("sha256"), str):
            errors.append(f"in-toto subject {name}: missing sha256 digest")
            continue
        try:
            declared_digest = _validate_sha256(digest_obj["sha256"], field_name=f"subject[{name}]")
        except ValueError as exc:
            errors.append(str(exc))
            continue

        target = (root / name).resolve()
        try:
            target.relative_to(root)
        except ValueError:
            errors.append(f"in-toto subject {name}: escapes bundle directory")
            continue
        if not target.is_file():
            errors.append(f"in-toto subject missing: {name}")
            continue
        actual_digest = _sha256_file(target)
        if actual_digest != declared_digest:
            errors.append(f"in-toto subject digest mismatch: {name}")

    predicate = statement.get("predicate")
    if not isinstance(predicate, Mapping):
        errors.append("in-toto predicate missing or not an object")
    else:
        if predicate.get("writes_summary_passed") is not False:
            errors.append("in-toto predicate writes_summary_passed must be false")
        if expected_reproducibility_hash is not None:
            actual_repro = str(predicate.get("reproducibility_hash") or "")
            if actual_repro != expected_reproducibility_hash:
                errors.append(
                    "in-toto predicate reproducibility_hash does not match bundle manifest"
                )
        if expected_derived_outcome is not None:
            verdict = predicate.get("verdict")
            actual_outcome = (
                str(verdict.get("derived_outcome") or "") if isinstance(verdict, Mapping) else ""
            )
            if actual_outcome != expected_derived_outcome:
                errors.append("in-toto predicate derived_outcome does not match bundle manifest")

    return (not errors, errors)


__all__ = [
    "AEROBIM_EVIDENCE_PREDICATE_TYPE",
    "IN_TOTO_STATEMENT_TYPE",
    "build_in_toto_evidence_statement",
    "verify_in_toto_evidence_statement",
]
