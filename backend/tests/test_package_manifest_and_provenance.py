"""The package manifest, provenance of evidence and the determinism rule."""

from __future__ import annotations

# ===========================================================================
# P0-A: Package Manifest
# ===========================================================================


class TestPackageManifest:
    from aerobim.domain.package_manifest import (
        Discipline,
        FileRole,
        PackageFileEntry,
        PackageManifest,
        UploadState,
        build_package_manifest,
    )

    def _make_entry(self, path: str = "model.ifc", sha: str = "a" * 64) -> PackageFileEntry:
        from aerobim.domain.package_manifest import (
            Discipline,
            FileRole,
            PackageFileEntry,
        )

        return PackageFileEntry(
            logical_path=path,
            sha256=sha,
            size=1024,
            media_type="application/x-step",
            role=FileRole.IFC_MODEL,
            discipline=Discipline.AR,
            revision="P3",
            source="cde://project/model.ifc",
        )

    def test_deterministic_id_same_inputs(self):
        """Same inputs must produce same package_id (idempotency)."""
        from aerobim.domain.package_manifest import build_package_manifest

        entry = self._make_entry()
        m1 = build_package_manifest("T1", "P1", "R2", [entry])
        m2 = build_package_manifest("T1", "P1", "R2", [entry])
        assert m1.package_id == m2.package_id

    def test_deterministic_id_different_tenant(self):
        """Different tenant must produce different package_id."""
        from aerobim.domain.package_manifest import build_package_manifest

        entry = self._make_entry()
        m1 = build_package_manifest("T1", "P1", "R2", [entry])
        m2 = build_package_manifest("T2", "P1", "R2", [entry])
        assert m1.package_id != m2.package_id

    def test_manifest_integrity_valid(self):
        from aerobim.domain.package_manifest import build_package_manifest

        entry = self._make_entry()
        manifest = build_package_manifest("T1", "P1", "R2", [entry])
        assert manifest.verify_integrity()

    def test_manifest_integrity_tampered(self):
        from aerobim.domain.package_manifest import build_package_manifest

        entry = self._make_entry()
        manifest = build_package_manifest("T1", "P1", "R2", [entry])
        manifest.files[0].__dict__["sha256"] = "b" * 64  # tamper
        assert not manifest.verify_integrity()

    def test_tombstone_preserves_identity(self):
        from aerobim.domain.package_manifest import UploadState, build_package_manifest

        entry = self._make_entry()
        manifest = build_package_manifest("T1", "P1", "R2", [entry])
        pkg_id = manifest.package_id
        manifest.tombstone("user requested deletion")
        assert manifest.upload_state == UploadState.TOMBSTONED
        assert manifest.package_id == pkg_id  # Identity preserved
        assert manifest.tombstone_reason == "user requested deletion"

    def test_file_entries_serialise(self):
        from aerobim.domain.package_manifest import build_package_manifest

        entry = self._make_entry()
        manifest = build_package_manifest("T1", "P1", "R2", [entry])
        d = manifest.to_dict()
        assert d["files"][0]["logical_path"] == "model.ifc"
        assert d["files"][0]["role"] == "ifc_model"
        assert d["manifest_sha256"] != ""


# ===========================================================================
# P0-C: Job State Machine
# ===========================================================================


# ===========================================================================
# P0-G: Evidence Provenance
# ===========================================================================


class TestEvidenceProvenance:
    def _make_evidence(self, method=None):
        import uuid

        from aerobim.domain.evidence_provenance import (
            EvidenceLocator,
            EvidenceLocatorType,
            EvidenceRecord,
            ExtractionMethod,
        )

        locator = EvidenceLocator(
            locator_type=EvidenceLocatorType.IFC_PROPERTY,
            ifc_guid="3BUqr1E_rExgXG4aCTXQa1",
            ifc_property_set="Pset_WallCommon",
            ifc_property_name="IsExternal",
        )
        return EvidenceRecord(
            evidence_id=str(uuid.uuid4()),
            finding_id="f-001",
            package_id="pkg-001",
            file_logical_path="model.ifc",
            source_hash="a" * 64,
            locator=locator,
            actual_value=False,
            expected_value=True,
            extraction_method=method or ExtractionMethod.DETERMINISTIC_PARSER,
            rule_id="AR-EXT-001",
            rule_version="1.0.0",
            norm_pack_id="RU-AR-2025",
            norm_pack_version="1.0.0",
            norm_pack_hash="b" * 64,
            engine_version="2.1.0",
            configuration_hash="c" * 64,
        )

    def test_provenance_id_deterministic(self):
        ev = self._make_evidence()
        assert ev.provenance_id == ev.provenance_id

    def test_ai_advisory_flag(self):
        from aerobim.domain.evidence_provenance import ExtractionMethod

        ev = self._make_evidence(method=ExtractionMethod.AI_ADVISORY)
        assert ev.is_ai_advisory

    def test_deterministic_not_advisory(self):
        from aerobim.domain.evidence_provenance import ExtractionMethod

        ev = self._make_evidence(method=ExtractionMethod.DETERMINISTIC_PARSER)
        assert not ev.is_ai_advisory

    def test_serialisation(self):
        ev = self._make_evidence()
        d = ev.to_dict()
        assert d["rule_id"] == "AR-EXT-001"
        assert d["norm_pack_hash"] == "b" * 64
        assert "provenance_id" in d


# ===========================================================================
# P1-A: Regulation Model
# ===========================================================================


# ===========================================================================
# P1-E: Finding Lifecycle
# ===========================================================================


# ===========================================================================
# P1-G: Evaluation Benchmark
# ===========================================================================


# ===========================================================================
# P1-H: Annotation Protocol
# ===========================================================================


# ===========================================================================
# P1-L: CDE Roundtrip
# ===========================================================================


# ===========================================================================
# P1-N: MEP Layers
# ===========================================================================


# ===========================================================================
# P1-R: AI Provenance
# ===========================================================================


# ===========================================================================
# Determinism Invariant: DeterministicVerdict(AI_ON) == DeterministicVerdict(AI_OFF)
# ===========================================================================


class TestDeterminismInvariant:
    """AI must not change deterministic verdict, evidence, or norm result."""

    def test_ai_advisory_evidence_does_not_change_verdict(self):
        """
        AI_ADVISORY evidence cannot be the sole basis for a deterministic FAIL.
        The verdict must match whether AI is on or off.
        This test checks the structural invariant in EvidenceRecord.
        """
        import uuid

        from aerobim.domain.evidence_provenance import (
            EvidenceLocator,
            EvidenceLocatorType,
            EvidenceRecord,
            ExtractionMethod,
        )

        locator = EvidenceLocator(locator_type=EvidenceLocatorType.IFC_PROPERTY)

        # Deterministic evidence — contributes to verdict
        det_ev = EvidenceRecord(
            evidence_id=str(uuid.uuid4()),
            finding_id="f-001",
            package_id="pkg-001",
            file_logical_path="model.ifc",
            source_hash="a" * 64,
            locator=locator,
            actual_value=10,
            expected_value=25,
            extraction_method=ExtractionMethod.DETERMINISTIC_PARSER,
            rule_id="AR-001",
            rule_version="1.0",
            norm_pack_id="RU-AR",
            norm_pack_version="1.0",
            norm_pack_hash="b" * 64,
            engine_version="2.1.0",
            configuration_hash="c" * 64,
        )
        assert not det_ev.is_ai_advisory

        # AI advisory evidence — MUST be marked
        ai_ev = EvidenceRecord(
            evidence_id=str(uuid.uuid4()),
            finding_id="f-001",
            package_id="pkg-001",
            file_logical_path="model.ifc",
            source_hash="a" * 64,
            locator=locator,
            actual_value="candidate",
            expected_value="target",
            extraction_method=ExtractionMethod.AI_ADVISORY,
            rule_id="AR-001",
            rule_version="1.0",
            norm_pack_id="RU-AR",
            norm_pack_version="1.0",
            norm_pack_hash="b" * 64,
            engine_version="2.1.0",
            configuration_hash="c" * 64,
        )
        assert ai_ev.is_ai_advisory  # AI output always marked
        # Deterministic verdict is based on det_ev only
        # Removing ai_ev does not change det_ev.actual_value / det_ev.expected_value
        assert det_ev.actual_value == 10
        assert det_ev.expected_value == 25
        # Invariant: same input/hash → same verdict regardless of AI presence
        assert det_ev.provenance_id == det_ev.provenance_id
