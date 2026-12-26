"""Tests for canonical in-toto Statement v1 evidence receipt."""

from __future__ import annotations

import hashlib
import json
import tempfile
from pathlib import Path

import pytest

from aerobim.domain.in_toto_attestation import (
    AEROBIM_EVIDENCE_PREDICATE_TYPE,
    IN_TOTO_STATEMENT_TYPE,
    build_in_toto_evidence_statement,
    verify_in_toto_evidence_statement,
)
from aerobim.tools.verify_evidence_bundle import verify_evidence_bundle

_PACK = Path(__file__).resolve().parents[2] / "samples" / "benchmarks" / "project-package-demo.json"


def test_in_toto_roundtrip_and_tamper_detection() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        target = root / "report.json"
        payload = b'{"ok": true}\n'
        target.write_bytes(payload)
        digest = hashlib.sha256(payload).hexdigest()

        stmt = build_in_toto_evidence_statement(
            subjects=[("report.json", digest)],
            report_id="r-1",
            pack_id="demo",
            code_version="0.1.0",
            reproducibility_hash="h-1",
            summary_passed=False,
            derived_outcome="BLOCKED",
            sources_chain_sha256=None,
            capability_statuses={"ids": "ok"},
            claim_boundary="fixture only",
            generated_at="2026-12-26T00:00:00+00:00",
        )
        assert stmt["_type"] == IN_TOTO_STATEMENT_TYPE
        assert stmt["predicateType"] == AEROBIM_EVIDENCE_PREDICATE_TYPE

        ok, errs = verify_in_toto_evidence_statement(
            stmt,
            bundle_dir=root,
            expected_reproducibility_hash="h-1",
            expected_derived_outcome="BLOCKED",
        )
        assert ok is True and errs == []

        target.write_bytes(b'{"ok": false}\n')
        ok_bad, errs_bad = verify_in_toto_evidence_statement(stmt, bundle_dir=root)
        assert ok_bad is False
        assert any("digest mismatch" in err for err in errs_bad)

        ok_drift, errs_drift = verify_in_toto_evidence_statement(
            stmt, bundle_dir=root, expected_reproducibility_hash="other"
        )
        assert ok_drift is False
        assert any("reproducibility_hash" in err for err in errs_drift)


def test_in_toto_rejects_path_traversal_subject() -> None:
    with pytest.raises(ValueError, match="unsafe"):
        build_in_toto_evidence_statement(
            subjects=[("../escape.json", "a" * 64)],
            report_id="r-1",
            pack_id="demo",
            code_version="0.1.0",
            reproducibility_hash="h-1",
            summary_passed=False,
            derived_outcome="BLOCKED",
            sources_chain_sha256=None,
            capability_statuses={},
            claim_boundary="fixture only",
            generated_at="2026-12-26T00:00:00+00:00",
        )


def test_exported_evidence_bundle_includes_verified_sarif_and_intoto() -> None:
    if not _PACK.is_file():
        pytest.skip("demo pack missing")
    from aerobim.tools.export_evidence_bundle import export_evidence_bundle

    with tempfile.TemporaryDirectory() as tmp:
        bundle_dir = Path(tmp) / "bundle"
        export_evidence_bundle(
            pack_path=_PACK,
            output_dir=bundle_dir,
            storage_dir=Path(tmp) / "storage",
        )
        assert (bundle_dir / "findings.sarif.json").is_file()
        assert (bundle_dir / "attestation.intoto.json").is_file()
        result = verify_evidence_bundle(bundle_dir)
        assert result["ok"] is True, result["errors"]
        assert result["in_toto_verified"] is True

        # Tampering with findings.sarif.json must fail both digest and in-toto verification.
        sarif_path = bundle_dir / "findings.sarif.json"
        sarif = json.loads(sarif_path.read_text(encoding="utf-8"))
        sarif["version"] = "1.0.0"
        sarif_path.write_text(json.dumps(sarif), encoding="utf-8")
        bad = verify_evidence_bundle(bundle_dir)
        assert bad["ok"] is False
        assert bad["in_toto_verified"] is False
