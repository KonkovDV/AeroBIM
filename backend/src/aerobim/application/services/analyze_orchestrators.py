"""Contour orchestrators for AnalyzeProjectPackageUseCase (RT-A God-UseCase split).

UseCase retains public ``execute()`` contract and DI surface; each orchestrator owns
one contour. Host methods stay on the UseCase for behavior parity — orchestrators
coordinate phases and make contour boundaries testable in isolation.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from typing import TYPE_CHECKING
from uuid import uuid4

from aerobim.application.services.capability_policy import build_signoff_policy
from aerobim.application.services.clause_consistency import (
    ClauseConsistencyService,
    ElementsOfRun,
    clauses_of,
)
from aerobim.application.services.compliance_agent_orchestrator import merge_advisory_sequences
from aerobim.application.services.confidence_scorer import score_confidence
from aerobim.application.services.customer_intake import CustomerIntakeGate
from aerobim.application.services.determinism_gate import build_evidence_universe
from aerobim.application.services.document_reading import PackageDocument
from aerobim.application.services.drawing_ifc_consistency import (
    DrawingIfcConsistencyService,
    merge_quantity_capability,
)
from aerobim.application.services.evidence_provenance_enricher import build_evidence_records
from aerobim.application.services.ids_compliance_runner import openrebar_requires_review
from aerobim.application.services.mark_consistency import MarkConsistencyService
from aerobim.application.services.package_file_entries import collect_file_entries
from aerobim.application.services.package_outcome import compute_package_outcome
from aerobim.core.config.signoff_profiles import SOFT_PROFILES
from aerobim.core.security.tenant_id import tenant_id_or_empty
from aerobim.domain.advisory_origin import deterministic_severity_counts
from aerobim.domain.advisory_remark_compose import finding_payload_from_issue
from aerobim.domain.annotation_ifc_matching import AnnotationIfcLink, match_annotations_to_regions
from aerobim.domain.clause_check import needed_kinds
from aerobim.domain.detail_callout import missing_detail_callouts
from aerobim.domain.document_intake import documents_block_outcome
from aerobim.domain.drawing_measure_disagree import disagreeing_drawing_measures
from aerobim.domain.drawing_region_hitl import (
    issues_for_hitl_regions,
    mark_regions_for_hitl,
    review_events_for_hitl_regions,
)
from aerobim.domain.finding_provenance import ensure_finding_provenance
from aerobim.domain.fixture_norm_bind import stamp_issues_with_fixture_norm
from aerobim.domain.hybrid.trust_policy import RouteTarget
from aerobim.domain.ifc_spatial_index import stamp_issues_with_spatial_location
from aerobim.domain.ingestion import (
    detect_annotation_sheet_identity_drift,
    detect_missing_drawing_sheet_identity,
    detect_revision_merge_conflicts,
)
from aerobim.domain.models import (
    CapabilityState,
    CapabilityStatus,
    ClashResult,
    DivergenceRecord,
    DrawingAnnotation,
    DrawingAsset,
    DrawingRegionRef,
    DrawingSource,
    FindingCategory,
    ParsedRequirement,
    Severity,
    ValidationIssue,
    ValidationReport,
    ValidationRequest,
    ValidationSummary,
    compute_issue_priority,
)
from aerobim.domain.norm_assist import IdsCompileDraft
from aerobim.domain.package_composition import (
    ModelReading,
    PackageComposition,
    composition_issues,
)
from aerobim.domain.package_manifest import PackageFileEntry
from aerobim.domain.package_outcome import summary_passed_from_outcome
from aerobim.domain.ports import IfcSpatialIndexProvider
from aerobim.domain.stamp_caption_above import (
    colliding_stamp_sheet_numbers,
    disagreeing_package_stamp_fields,
    disagreeing_stamp_and_body_titles,
    unmarked_stamp_revisions,
)
from aerobim.domain.system_capabilities import enforce_honesty_capabilities


def drawing_seam_issues(
    drawing_sources: Sequence[DrawingSource],
    annotations: Sequence[DrawingAnnotation],
) -> tuple[ValidationIssue, ...]:
    """Every sheet seam, in one order, for both analyze paths.

    A page of one file is not a second document. A stamp reading is not a
    measure. None of these warnings writes ``summary.passed`` by itself.
    """

    return (
        *detect_missing_drawing_sheet_identity(drawing_sources),
        *detect_annotation_sheet_identity_drift(drawing_sources, annotations),
        *disagreeing_package_stamp_fields(annotations),
        *colliding_stamp_sheet_numbers(annotations),
        *disagreeing_stamp_and_body_titles(annotations),
        *unmarked_stamp_revisions(annotations),
        *disagreeing_drawing_measures(annotations),
        *missing_detail_callouts(annotations),
    )


@dataclass(frozen=True)
class DrawingFindings:
    """Rule match and sheet seams. The same pair runs with or without a model."""

    drawing_issues: tuple[ValidationIssue, ...]
    sheet_identity_issues: tuple[ValidationIssue, ...]


@dataclass(frozen=True)
class PackageDocumentFindings:
    """Checks that read the package, not the IFC model."""

    cross_document_issues: tuple[ValidationIssue, ...]
    revision_merge_issues: tuple[ValidationIssue, ...]
    section_pairing_issues: tuple[ValidationIssue, ...]
    section_pairing_capability: CapabilityStatus
    reinforcement_provenance_issues: tuple[ValidationIssue, ...]
    load_issues: tuple[ValidationIssue, ...]
    calculation_match: CapabilityStatus
    logic_issues: tuple[ValidationIssue, ...]
    signature_capability: CapabilityStatus | None
    signature_issues: tuple[ValidationIssue, ...]
    package_completeness_capability: CapabilityStatus | None
    package_completeness_issues: tuple[ValidationIssue, ...]


if TYPE_CHECKING:
    from aerobim.application.use_cases.analyze_project_package import AnalyzeProjectPackageUseCase


@dataclass(frozen=True)
class IngestionBundle:
    request: ValidationRequest
    requirements: tuple[ParsedRequirement, ...]
    drawing_annotations: tuple[DrawingAnnotation, ...]
    drawing_regions: tuple[DrawingRegionRef, ...]
    drawing_assets: tuple[DrawingAsset, ...]
    raster_annotation_count: int
    cad_capability: CapabilityStatus
    cad_issues: tuple[ValidationIssue, ...]
    region_hitl_issues: tuple[ValidationIssue, ...]
    norm_pack_capability: CapabilityStatus
    norm_pack_issues: tuple[ValidationIssue, ...]
    office_capability: CapabilityStatus | None = None
    documents: tuple[PackageDocument, ...] = ()
    document_issues: tuple[ValidationIssue, ...] = ()
    composition: PackageComposition = PackageComposition(has_model=False)
    composition_issues: tuple[ValidationIssue, ...] = ()
    annotation_ifc_links: tuple[AnnotationIfcLink, ...] = ()
    extraction_integrity: CapabilityStatus | None = None
    raster_issues: tuple[ValidationIssue, ...] = ()
    # P0-manifest: file entries where sha256 is known from the upload layer.
    # Empty for fixture/dev runs; build_evidence_records falls back to
    # sha256(request_id) in that case.
    file_entries: tuple[PackageFileEntry, ...] = ()


@dataclass(frozen=True)
class DeterministicBundle:
    schema_issues: tuple[ValidationIssue, ...]
    schema_request_id: str | None
    ids_audit_issues: tuple[ValidationIssue, ...]
    ids_issues: tuple[ValidationIssue, ...]
    ifc_issues: tuple[ValidationIssue, ...]
    drawing_issues: tuple[ValidationIssue, ...]
    cross_document_issues: tuple[ValidationIssue, ...]
    revision_merge_issues: tuple[ValidationIssue, ...]
    section_pairing_issues: tuple[ValidationIssue, ...]
    section_pairing_capability: CapabilityStatus
    reinforcement_provenance_issues: tuple[ValidationIssue, ...]
    clash_results: tuple[ClashResult, ...]
    clash_capability: CapabilityStatus
    clash_issues: tuple[ValidationIssue, ...]
    mep_capability: CapabilityStatus
    mep_issues: tuple[ValidationIssue, ...]
    quantity_issues: tuple[ValidationIssue, ...]
    quantity_capability: CapabilityStatus | None
    load_issues: tuple[ValidationIssue, ...]
    calculation_match: CapabilityStatus
    logic_issues: tuple[ValidationIssue, ...]
    engine_issues: tuple[ValidationIssue, ...]
    signature_capability: CapabilityStatus | None = None
    signature_issues: tuple[ValidationIssue, ...] = ()
    package_completeness_capability: CapabilityStatus | None = None
    package_completeness_issues: tuple[ValidationIssue, ...] = ()
    stage_ms: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class AdvisoryBundle:
    advisory_issues: tuple[ValidationIssue, ...]
    advisory_ids_draft: IdsCompileDraft | None
    reconciled_issues: tuple[ValidationIssue, ...]
    divergences: tuple[DivergenceRecord, ...]
    tool_traces: tuple[dict[str, object], ...] = ()
    advisory_suppressed: bool = False
    """True when HybridRouteGate blocked advisory observation creation (WP-02)."""


class IngestionOrchestrator:
    """INGESTION contour — requirements, drawings, CAD, office hydrate."""

    def __init__(self, host: AnalyzeProjectPackageUseCase) -> None:
        self._host = host

    def run(self, request: ValidationRequest) -> IngestionBundle:
        reader = self._host._document_reader()
        package = reader.read(request)
        request, unread_model = self._without_unread_model(package.request)
        extracted = reader.requirements(package)
        structured_requirements = [
            replace(req, confidence=score_confidence(req)) for req in extracted.structured
        ]
        synthesized_requirements = [
            replace(req, confidence=score_confidence(req)) for req in extracted.synthesized
        ]
        norm_pack_requirements, norm_pack_capability = (
            self._host._ingestion_service().collect_norm_pack_requirements(request)
        )
        norm_pack_issues: list[ValidationIssue] = []
        if norm_pack_capability.status is CapabilityState.FAILED:
            norm_pack_issues.append(
                ValidationIssue(
                    rule_id="AEROBIM-NORM-PACK",
                    severity=Severity.ERROR,
                    message=norm_pack_capability.reason
                    or "Configured norm rule pack failed to load",
                    category=FindingCategory.IFC_VALIDATION,
                )
            )
        requirements = tuple(
            [*structured_requirements, *synthesized_requirements, *norm_pack_requirements]
        )
        drawing_ingest = self._host._ingestion_service().ingest_drawing_sources(request)
        annotation_list = drawing_ingest.annotations
        region_list = drawing_ingest.regions
        raster_annotation_count = drawing_ingest.raster_yield
        cad_annotations, cad_capability, cad_issues = (
            self._host._ingestion_service().run_cad_ingest(request)
        )
        drawing_annotations = tuple([*annotation_list, *cad_annotations])
        drawing_regions = mark_regions_for_hitl(tuple(region_list), drawing_annotations)
        region_hitl_issues = tuple(issues_for_hitl_regions(drawing_regions))
        annotation_ifc_links = tuple(
            match_annotations_to_regions(
                drawing_annotations,
                drawing_regions,
                requirements=requirements,
            )
        )
        drawing_assets = tuple(self._host._ingestion_service().collect_drawing_assets(request))
        extraction_integrity = self._host._probe_extraction_integrity(request)
        # P0-manifest: collect file entries where sha256 is known from the
        # upload layer. Empty on fixture/dev runs; package_id falls back to
        # sha256(request_id) in build_evidence_records.
        file_entries = collect_file_entries(package.request)
        document_issues = reader.issues(extracted.documents)
        composition = PackageComposition(
            has_model=request.ifc_path is not None,
            has_sheets=bool(request.drawing_sources),
            has_ids=request.ids_path is not None,
            has_unclear_documents=documents_block_outcome(document_issues),
            requirements=len(requirements),
            table_rows=sum(len(document.facts) for document in extracted.documents),
            model_unread=unread_model,
            model_name=package.request.ifc_path.name if package.request.ifc_path else "",
        )
        return IngestionBundle(
            request=request,
            requirements=requirements,
            drawing_annotations=drawing_annotations,
            drawing_regions=drawing_regions,
            drawing_assets=drawing_assets,
            raster_annotation_count=raster_annotation_count,
            cad_capability=cad_capability,
            cad_issues=tuple(cad_issues),
            region_hitl_issues=region_hitl_issues,
            norm_pack_capability=norm_pack_capability,
            norm_pack_issues=tuple(norm_pack_issues),
            office_capability=package.capability,
            documents=extracted.documents,
            document_issues=document_issues,
            composition=composition,
            composition_issues=composition_issues(composition),
            annotation_ifc_links=annotation_ifc_links,
            extraction_integrity=extraction_integrity,
            raster_issues=tuple(drawing_ingest.issues),
            file_entries=file_entries,
        )

    def _without_unread_model(
        self, request: ValidationRequest
    ) -> tuple[ValidationRequest, ModelReading | None]:
        """Take a model that did not open whole out of the checks.

        A cut-off file opens as a part of the building: findings about it would
        be false, and silence about it would read as approval.
        """

        probe = getattr(self._host, "_model_reading_probe", None)
        if probe is None or request.ifc_path is None or not request.ifc_path.exists():
            return request, None
        reading = probe.probe(request.ifc_path)
        if reading.problem is None:
            return request, None
        return replace(request, ifc_path=None), reading


class DeterministicValidationOrchestrator:
    """DETERMINISTIC_VALIDATION — only contour that feeds summary.passed truth."""

    def __init__(self, host: AnalyzeProjectPackageUseCase) -> None:
        self._host = host

    def run(
        self,
        request: ValidationRequest,
        ingested: IngestionBundle,
    ) -> DeterministicBundle:
        requirements = ingested.requirements
        if request.ifc_path is None:
            started = perf_counter()
            bundle = self._run_document_only(request, ingested)
            return replace(
                bundle,
                stage_ms={
                    "ifc": 0,
                    "ids": 0,
                    "drawing": 0,
                    "cross-doc": max(0, int((perf_counter() - started) * 1000)),
                    "clash": 0,
                },
            )

        t0 = perf_counter()
        schema_issues = list(self._host._ids_runner().collect_schema_issues(request.ifc_path))
        schema_request_id, schema_remote_issues = self._host._ids_runner().submit_bsi_validation(
            request.ifc_path
        )
        schema_issues.extend(schema_remote_issues)
        schema_issues_t = tuple(schema_issues)
        ids_audit_issues = tuple(self._host._ids_runner().collect_ids_audit_issues(request))
        has_ids_audit_blocker = any(
            item.rule_id == "AEROBIM-IDS-AUDIT" and item.severity is Severity.ERROR
            for item in ids_audit_issues
        )
        ids_issues = (
            ()
            if has_ids_audit_blocker
            else tuple(self._host._ids_runner().collect_ids_issues(request))
        )
        ids_ms = max(0, int((perf_counter() - t0) * 1000))
        t1 = perf_counter()
        clauses = clauses_of(ingested.documents)
        in_words = {item.requirement.rule_id for item in clauses}
        # The property rules know no words such as «несущие», so sentences have their own check.
        rules = tuple(item for item in requirements if item.rule_id not in in_words)
        # Always run IFC GlobalId + unit-scale validation when property rules or
        # narrative clauses are present; IDS-only packs leave validation to IfcTester.
        ifc_issues = (
            tuple(self._host._ifc_validator.validate(request.ifc_path, rules))
            if (rules or clauses)
            else ()
        )
        ifc_ms = max(0, int((perf_counter() - t1) * 1000))
        t2 = perf_counter()
        drawing = self._drawing_findings(request, ingested)
        drawing_issues = drawing.drawing_issues
        sheet_identity_issues = drawing.sheet_identity_issues
        drawing_ms = max(0, int((perf_counter() - t2) * 1000))
        t3 = perf_counter()
        package_docs = self._package_document_findings(request, ingested)
        cross_document_issues = package_docs.cross_document_issues
        revision_merge_issues = package_docs.revision_merge_issues
        section_pairing_issues = package_docs.section_pairing_issues
        section_pairing_capability = package_docs.section_pairing_capability
        reinforcement_provenance_issues = package_docs.reinforcement_provenance_issues
        t4 = perf_counter()
        clash_results, clash_capability, clash_issues = (
            self._host._clash_runner().run_clash_detection(request.ifc_path)
        )
        mep_capability, mep_issues = self._host._mep_probe().probe(request.ifc_path)
        quantity_issues, quantity_capability = self._host._clash_runner().run_quantity_consistency(
            request.ifc_path, rules
        )
        drawing_ifc_issues, drawing_ifc_capability = DrawingIfcConsistencyService(
            extractor=self._host._wall_width_extractor,
        ).evaluate(
            ifc_path=request.ifc_path,
            annotations=ingested.drawing_annotations,
            drawing_sources=request.drawing_sources,
            ifc_revision=request.revision,
        )
        reader = self._host._marked_element_reader
        elements = ElementsOfRun(reader, also=needed_kinds(clauses)) if reader else None
        clause_issues, clause_capability = ClauseConsistencyService(elements).evaluate(
            ifc_path=request.ifc_path,
            documents=ingested.documents,
            annotations=ingested.drawing_annotations,
        )
        mark_issues, mark_capability = MarkConsistencyService(elements).evaluate(
            ifc_path=request.ifc_path,
            documents=ingested.documents,
            annotations=ingested.drawing_annotations,
            drawing_sources=request.drawing_sources,
            ifc_revision=request.revision,
        )
        quantity_issues = [*clause_issues, *quantity_issues, *drawing_ifc_issues, *mark_issues]
        for incoming in (drawing_ifc_capability, clause_capability, mark_capability):
            quantity_capability = merge_quantity_capability(quantity_capability, incoming)
        clash_ms = max(0, int((perf_counter() - t4) * 1000))
        load_issues = package_docs.load_issues
        calculation_match = package_docs.calculation_match
        logic_issues = package_docs.logic_issues
        signature_capability = package_docs.signature_capability
        signature_issues = package_docs.signature_issues
        package_completeness_capability = package_docs.package_completeness_capability
        package_completeness_issues = package_docs.package_completeness_issues
        cross_ms = max(0, int((perf_counter() - t3) * 1000) - clash_ms)
        engine_issues = tuple(
            [
                *schema_issues_t,
                *ids_audit_issues,
                *ifc_issues,
                *drawing_issues,
                *sheet_identity_issues,
                *cross_document_issues,
                *revision_merge_issues,
                *section_pairing_issues,
                *reinforcement_provenance_issues,
                *ids_issues,
                *clash_issues,
                *mep_issues,
                *ingested.composition_issues,
                *ingested.document_issues,
                *ingested.norm_pack_issues,
                *ingested.cad_issues,
                *quantity_issues,
                *load_issues,
                *logic_issues,
                *ingested.region_hitl_issues,
                *ingested.raster_issues,
                *signature_issues,
                *package_completeness_issues,
            ]
        )
        bundle = DeterministicBundle(
            schema_issues=schema_issues_t,
            schema_request_id=schema_request_id,
            ids_audit_issues=ids_audit_issues,
            ids_issues=ids_issues,
            ifc_issues=ifc_issues,
            drawing_issues=drawing_issues,
            cross_document_issues=cross_document_issues,
            revision_merge_issues=revision_merge_issues,
            section_pairing_issues=tuple(section_pairing_issues),
            section_pairing_capability=section_pairing_capability,
            reinforcement_provenance_issues=reinforcement_provenance_issues,
            clash_results=tuple(clash_results),
            clash_capability=clash_capability,
            clash_issues=tuple(clash_issues),
            mep_capability=mep_capability,
            mep_issues=tuple(mep_issues),
            quantity_issues=tuple(quantity_issues),
            quantity_capability=quantity_capability,
            load_issues=tuple(load_issues),
            calculation_match=calculation_match,
            logic_issues=tuple(logic_issues),
            engine_issues=engine_issues,
            signature_capability=signature_capability,
            signature_issues=tuple(signature_issues),
            package_completeness_capability=package_completeness_capability,
            package_completeness_issues=tuple(package_completeness_issues),
            stage_ms={
                "ifc": ifc_ms,
                "ids": ids_ms,
                "drawing": drawing_ms,
                "cross-doc": max(0, cross_ms),
                "clash": clash_ms,
            },
        )
        return bundle

    def _run_document_only(
        self,
        request: ValidationRequest,
        ingested: IngestionBundle,
    ) -> DeterministicBundle:
        """Partial package: no IFC — skip model-bound engines; keep document checks."""
        skip = CapabilityStatus(
            CapabilityState.SKIPPED,
            "ifc_path omitted — document/partial package mode; IFC engines not evaluated",
        )
        if getattr(self._host, "_require_clash", False):
            clash_capability = CapabilityStatus(
                CapabilityState.FAILED,
                "clash required but ifc_path omitted (document-only analyze)",
            )
            clash_issues: tuple[ValidationIssue, ...] = (
                ValidationIssue(
                    rule_id="AEROBIM-CLASH-CAPABILITY",
                    severity=Severity.ERROR,
                    message="Clash detection required but ifc_path was omitted",
                    category=FindingCategory.SPATIAL,
                    source_id="clash",
                ),
            )
        else:
            clash_capability = skip
            clash_issues = ()
        if getattr(self._host, "_require_mep_system_clash", False):
            mep_capability = CapabilityStatus(
                CapabilityState.FAILED,
                "MEP system clash required but ifc_path omitted",
            )
        else:
            # Honesty surface: mep_system_clash must not use SKIPPED.
            mep_capability = CapabilityStatus(
                CapabilityState.NOT_VERIFIED,
                "ifc_path omitted — MEP system graph not evaluated (document-only)",
            )
        ids_audit_issues = tuple(self._host._ids_runner().collect_ids_audit_issues(request))
        # IDS against IFC cannot run without a model.
        ids_issues: tuple[ValidationIssue, ...]
        if request.ids_path is not None:
            ids_issues = (
                ValidationIssue(
                    rule_id="AEROBIM-IDS-CAPABILITY",
                    severity=Severity.ERROR,
                    message="IDS validation requested but ifc_path was omitted",
                    category=FindingCategory.IFC_VALIDATION,
                    source_id="ids",
                ),
            )
        else:
            ids_issues = ()
        drawing = self._drawing_findings(request, ingested)
        drawing_issues = drawing.drawing_issues
        sheet_identity_issues = drawing.sheet_identity_issues
        package_docs = self._package_document_findings(request, ingested)
        cross_document_issues = package_docs.cross_document_issues
        revision_merge_issues = package_docs.revision_merge_issues
        section_pairing_issues = package_docs.section_pairing_issues
        section_pairing_capability = package_docs.section_pairing_capability
        reinforcement_provenance_issues = package_docs.reinforcement_provenance_issues
        load_issues = package_docs.load_issues
        calculation_match = package_docs.calculation_match
        logic_issues = package_docs.logic_issues
        signature_capability = package_docs.signature_capability
        signature_issues = package_docs.signature_issues
        package_completeness_capability = package_docs.package_completeness_capability
        package_completeness_issues = package_docs.package_completeness_issues
        clause_issues, _open = ClauseConsistencyService().evaluate(
            ifc_path=None,
            documents=ingested.documents,
            annotations=ingested.drawing_annotations,
        )
        mark_issues, _capability = MarkConsistencyService().evaluate(
            ifc_path=None,
            documents=ingested.documents,
            annotations=ingested.drawing_annotations,
            drawing_sources=request.drawing_sources,
        )
        mark_issues = (*clause_issues, *mark_issues)
        engine_issues = tuple(
            [
                *ids_audit_issues,
                *ids_issues,
                *drawing_issues,
                *sheet_identity_issues,
                *cross_document_issues,
                *revision_merge_issues,
                *section_pairing_issues,
                *reinforcement_provenance_issues,
                *clash_issues,
                *ingested.composition_issues,
                *ingested.document_issues,
                *ingested.norm_pack_issues,
                *ingested.cad_issues,
                *mark_issues,
                *load_issues,
                *logic_issues,
                *ingested.region_hitl_issues,
                *ingested.raster_issues,
                *signature_issues,
                *package_completeness_issues,
            ]
        )
        return DeterministicBundle(
            schema_issues=(),
            schema_request_id=None,
            ids_audit_issues=ids_audit_issues,
            ids_issues=ids_issues,
            ifc_issues=(),
            drawing_issues=drawing_issues,
            cross_document_issues=cross_document_issues,
            revision_merge_issues=revision_merge_issues,
            section_pairing_issues=tuple(section_pairing_issues),
            section_pairing_capability=section_pairing_capability,
            reinforcement_provenance_issues=reinforcement_provenance_issues,
            clash_results=(),
            clash_capability=clash_capability,
            clash_issues=clash_issues,
            mep_capability=mep_capability,
            mep_issues=(),
            quantity_issues=mark_issues,
            quantity_capability=skip,
            load_issues=tuple(load_issues),
            calculation_match=calculation_match,
            logic_issues=tuple(logic_issues),
            engine_issues=engine_issues,
            signature_capability=signature_capability,
            signature_issues=tuple(signature_issues),
            package_completeness_capability=package_completeness_capability,
            package_completeness_issues=tuple(package_completeness_issues),
        )

    def _drawing_findings(
        self,
        request: ValidationRequest,
        ingested: IngestionBundle,
    ) -> DrawingFindings:
        return DrawingFindings(
            drawing_issues=tuple(
                self._host._annotation_validator().validate(
                    ingested.requirements,
                    ingested.drawing_annotations,
                )
            ),
            sheet_identity_issues=drawing_seam_issues(
                request.drawing_sources,
                ingested.drawing_annotations,
            ),
        )

    def _package_document_findings(
        self,
        request: ValidationRequest,
        ingested: IngestionBundle,
    ) -> PackageDocumentFindings:
        """Package checks shared by the model path and the document-only path.

        A hard profile forces reinforcement provenance. A soft profile stays
        advisory. Neither path writes ``summary.passed`` from these issues
        alone: the outcome rule still does that.
        """

        section_pairing_issues, section_pairing_capability = (
            self._host._ids_runner().collect_section_pairing_issues(request)
        )
        reinforcement_mode = request.reinforcement_provenance_mode
        if getattr(self._host, "_hard_signoff_profile", False):
            reinforcement_mode = "enforced"
        load_issues, calculation_match = self._host._clash_runner().run_load_evidence(request)
        logic_issues = self._host._clash_runner().run_logic_consistency(request)
        signature_capability, signature_issues = self._host._signature_runner().run_signature_audit(
            request
        )
        package_completeness_capability, package_completeness_issues = (
            self._host._signature_runner().run_package_completeness(request)
        )
        return PackageDocumentFindings(
            cross_document_issues=tuple(
                self._host._cross_doc_detector().detect(ingested.requirements)
            ),
            revision_merge_issues=tuple(
                detect_revision_merge_conflicts(
                    self._host._ingestion_service().collect_identity_sources(request)
                )
            ),
            section_pairing_issues=tuple(section_pairing_issues),
            section_pairing_capability=section_pairing_capability,
            reinforcement_provenance_issues=tuple(
                self._host._ids_runner().apply_openrebar_provenance_policy(
                    self._host._external_evidence_verifier.verify(request),
                    reinforcement_mode,
                )
            ),
            load_issues=tuple(load_issues),
            calculation_match=calculation_match,
            logic_issues=tuple(logic_issues),
            signature_capability=signature_capability,
            signature_issues=tuple(signature_issues),
            package_completeness_capability=package_completeness_capability,
            package_completeness_issues=tuple(package_completeness_issues),
        )


class AdvisoryOrchestrator:
    """AI_ADVISORY — agent + DeterminismGate; never writes summary.passed alone.

    WP-02: ``HybridRouteGate`` is a mandatory pre-gate. When the route is not
    allowed, no advisory observation is created (empty findings / no agent run),
    and a gate audit row is recorded on ``tool_traces``.
    """

    def __init__(self, host: AnalyzeProjectPackageUseCase) -> None:
        self._host = host

    def run(
        self,
        request: ValidationRequest,
        deterministic: DeterministicBundle,
        ingested: IngestionBundle | None = None,
    ) -> AdvisoryBundle:
        gate_trace, allowed = self._evaluate_hybrid_pre_gate(request)
        agent_advisory: tuple[ValidationIssue, ...] = ()
        advisory_ids_draft = None
        tool_traces: list[dict[str, object]] = []
        if gate_trace is not None:
            tool_traces.append(gate_trace)

        if allowed:
            if self._host._compliance_agent is not None:
                agent_result = self._host._compliance_agent.run(request)
                agent_advisory = agent_result.advisory_issues
                advisory_ids_draft = agent_result.ids_draft
                tool_traces.extend(agent_result.tool_traces or ())
            injected = self._host._advisory_issues
        else:
            # Fail closed: do not create advisory observations (including injected ones).
            injected = ()

        # TZ row 19: local IFC space inventory candidates (no egress). Always eligible —
        # HybridRouteGate only suppresses external/agent advisory, not local inventory.
        space_candidates: tuple[ValidationIssue, ...] = ()
        extractor = getattr(self._host, "_space_inventory_extractor", None)
        if (
            getattr(self._host, "_space_efficiency_advisory_enabled", False)
            and request.ifc_path is not None
            and extractor is not None
        ):
            from aerobim.domain.space_efficiency_advisory import (
                build_space_efficiency_candidates,
            )

            spaces = extractor.extract(request.ifc_path)
            space_candidates = build_space_efficiency_candidates(spaces)
            if space_candidates:
                tool_traces.append(
                    {
                        "tool": "space_efficiency_advisory",
                        "status": "ok",
                        "spaces": len(spaces),
                        "candidates": len(space_candidates),
                        "verdict_impact": "none",
                        "claim": "ADVISORY_ONLY; no efficiency threshold; expert confirmation",
                    }
                )

        # Wave J: ground advisory references against the deterministic universe.
        evidence_universe = build_evidence_universe(
            engine_issues=deterministic.engine_issues,
            requirements=ingested.requirements if ingested is not None else (),
            clash_results=deterministic.clash_results,
            drawing_annotations=(ingested.drawing_annotations if ingested is not None else ()),
        )
        reconciled_issues, divergences = self._host._determinism_gate.reconcile(
            engine_issues=list(deterministic.engine_issues),
            advisory_issues=merge_advisory_sequences(
                injected,
                agent_advisory,
                space_candidates,
            ),
            evidence_universe=evidence_universe,
        )
        return AdvisoryBundle(
            advisory_issues=agent_advisory if allowed else (),
            advisory_ids_draft=advisory_ids_draft if allowed else None,
            reconciled_issues=tuple(reconciled_issues),
            divergences=tuple(divergences),
            tool_traces=tuple(tool_traces),
            advisory_suppressed=not allowed,
        )

    def _evaluate_hybrid_pre_gate(
        self, request: ValidationRequest
    ) -> tuple[dict[str, object] | None, bool]:
        """Return (audit_trace, may_create_advisory). Missing gate → suppress."""

        from aerobim.domain.hybrid.trust_policy import RouteTarget

        gate = getattr(self._host, "_hybrid_route_gate", None)
        if gate is None:
            return (
                {
                    "tool": "hybrid_route_gate",
                    "status": "blocked",
                    "reason": "hybrid_route_gate not configured; advisory suppressed",
                    "egress_bytes_estimate": 0,
                    "verdict_impact": "none",
                },
                False,
            )
        tenant_id = tenant_id_or_empty(request.tenant_id)
        result = gate.evaluate(
            object_kind=_advisory_object_kind(request),
            target=RouteTarget.LOCAL,
            tenant_id=tenant_id,
            task_type="advisory_compliance_agent",
            request_id=request.request_id,
            project_id=request.project_id,
            payload=None,
        )
        trace = {
            "tool": "hybrid_route_gate",
            "status": result.decision.status.value,
            "allowed": result.may_create_advisory,
            "may_call_external": result.may_call_external,
            "reason": result.decision.reason,
            "classification": result.decision.classification.value,
            "target": result.decision.target.value,
            "egress_bytes_estimate": result.egress_bytes_estimate,
            "verdict_impact": result.audit_event.verdict_impact,
            "event_id": result.audit_event.event_id,
        }
        return trace, result.may_create_advisory


_PUBLIC_CORPUS_CHILDREN = frozenset(
    {
        "ifc",
        "drawings",
        "packages",
        "ids",
        "benchmarks",
        "bcf-xsd",
        "ids-xsd",
        "requirements",
        "mep",
        "cad",
        "config",
    }
)


def _advisory_object_kind(request: ValidationRequest) -> str:
    """Conservative object kind for advisory routing (never PUBLIC by default).

    Trusted public fixtures are only repo corpus trees under discrete ``samples`` /
    ``fixtures`` path components followed by a known public child (``ifc``, …).

    Mixed packages (public IFC + tenant text/drawing) stay confidential: every
    actually submitted path must be a public fixture.
    """

    paths: list[Path] = []
    ifc = getattr(request, "ifc_path", None)
    if ifc is not None:
        paths.append(Path(str(ifc)))
    for source in (
        getattr(request, "requirement_source", None),
        getattr(request, "technical_spec_source", None),
        getattr(request, "calculation_source", None),
        *(getattr(request, "other_documents", None) or ()),
    ):
        path = getattr(source, "path", None) if source is not None else None
        if path is not None:
            paths.append(Path(str(path)))
    for drawing in getattr(request, "drawing_sources", ()) or ():
        path = getattr(drawing, "path", None)
        if path is not None:
            paths.append(Path(str(path)))
    if not paths:
        return "ifc"
    kinds = [_path_object_kind(path) for path in paths]
    if all(kind == "public_fixture" for kind in kinds):
        return "public_fixture"
    return "ifc"


def _path_object_kind(raw: Path) -> str:
    parts = [part.lower() for part in Path(str(raw)).parts]
    if "tenants" in parts or "uploads" in parts or "customer" in parts:
        return "ifc"
    for index, part in enumerate(parts):
        if part not in {"samples", "fixtures"}:
            continue
        if index + 1 >= len(parts):
            continue
        if parts[index + 1] in _PUBLIC_CORPUS_CHILDREN:
            return "public_fixture"
    return "ifc"


_OVERLAY_GATE_MASK_RULES = {
    "payload_sha256": "keep",
    "finding_count": "keep",
    "object_kind": "keep",
    "findings_json": "keep",
}


def _overlay_payload_digest(findings: list[dict[str, object]]) -> str:
    blob = json.dumps(findings, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _llm_overlay_route_target(provider: object) -> RouteTarget:
    """Studio/cloud OpenAI-compat → PUBLIC; local weights / mock → LOCAL (RT-030)."""

    name = (
        str(getattr(provider, "provider", None) or getattr(provider, "_provider", "") or "")
        .strip()
        .lower()
    )
    if "yandex" in name or name in {"openai", "openai-compat", "openai_compat"}:
        return RouteTarget.PUBLIC
    return RouteTarget.LOCAL


class EvidenceAssembler:
    """EVIDENCE_REPORTING — provenance, remarks, capabilities, persist."""

    def __init__(self, host: AnalyzeProjectPackageUseCase) -> None:
        self._host = host

    def _evaluate_llm_overlay_gate(
        self,
        request: ValidationRequest,
        issues: Sequence[ValidationIssue] = (),
    ) -> tuple[bool, dict[str, object] | None, list[dict[str, object]] | None]:
        """HybridRouteGate before Studio/local remark overlay (RT-030 / WP-02 / RT05).

        Missing gate → suppress. Cloud (Yandex) uses PUBLIC target — CONFIDENTIAL IFC
        packages stay blocked (Claims Lock). Local/mock uses LOCAL. PUBLIC egress
        requires a bound payload digest + PrivacyGuard; ``payload=None`` is not
        later-document approval.
        """

        from aerobim.domain.hybrid.trust_policy import RouteStatus
        from aerobim.domain.llm_advisory import DisabledLlmProvider

        provider = getattr(self._host, "_llm_advisory_provider", None)
        if provider is None or isinstance(provider, DisabledLlmProvider):
            return True, None, None

        gate = getattr(self._host, "_hybrid_route_gate", None)
        if gate is None:
            return (
                False,
                {
                    "tool": "hybrid_route_gate",
                    "status": "blocked",
                    "task_type": "advisory_remark_overlay",
                    "reason": "hybrid_route_gate not configured; llm overlay suppressed",
                    "egress_bytes_estimate": 0,
                    "verdict_impact": "none",
                },
                None,
            )

        target = _llm_overlay_route_target(provider)
        tenant_id = tenant_id_or_empty(request.tenant_id)
        findings = [finding_payload_from_issue(issue) for issue in issues]
        digest = _overlay_payload_digest(findings)
        payload = {
            "payload_sha256": digest,
            "finding_count": len(findings),
            "object_kind": _advisory_object_kind(request),
            "findings_json": json.dumps(
                findings, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ),
        }
        result = gate.evaluate(
            object_kind=_advisory_object_kind(request),
            target=target,
            tenant_id=tenant_id,
            task_type="advisory_remark_overlay",
            request_id=request.request_id,
            project_id=request.project_id,
            payload=payload,
            mask_rules=_OVERLAY_GATE_MASK_RULES,
        )
        if target is RouteTarget.PUBLIC:
            allowed = result.may_call_external
        else:
            allowed = result.may_create_advisory
        if result.decision.status is RouteStatus.HUMAN_REVIEW:
            allowed = False
        prepared_out: list[dict[str, object]] | None = None
        if allowed:
            if not result.decision.external_call:
                prepared_out = findings
            else:
                gated = result.masked if isinstance(result.masked, dict) else None
                raw = gated.get("findings_json") if gated else None
                prepared: list[dict[str, object]] | None = None
                if isinstance(raw, str):
                    try:
                        loaded = json.loads(raw)
                    except json.JSONDecodeError:
                        loaded = None
                    if isinstance(loaded, list):
                        prepared = loaded
                if prepared is None:
                    allowed = False
                else:
                    again = _overlay_payload_digest(prepared)
                    if again != digest:
                        allowed = False
                    else:
                        prepared_out = prepared
        trace = {
            "tool": "hybrid_route_gate",
            "status": result.decision.status.value,
            "allowed": allowed,
            "may_call_external": result.may_call_external,
            "reason": result.decision.reason,
            "classification": result.decision.classification.value,
            "target": result.decision.target.value,
            "task_type": "advisory_remark_overlay",
            "payload_sha256": digest,
            "egress_bytes_estimate": result.egress_bytes_estimate,
            "verdict_impact": result.audit_event.verdict_impact,
            "event_id": result.audit_event.event_id,
        }
        return allowed, trace, prepared_out

    def assemble(
        self,
        request: ValidationRequest,
        ingested: IngestionBundle,
        deterministic: DeterministicBundle,
        advisory: AdvisoryBundle,
        *,
        persist: bool = True,
    ) -> ValidationReport:
        intake_issues: list[ValidationIssue] = []
        # A document nobody read or understood is missing evidence, not a pass.
        intake_blocked = bool(ingested.composition_issues) or documents_block_outcome(
            ingested.document_issues
        )
        # Phase B: only customer_pilot requires full customer intake (not fixture/dev CI).
        if self._host._signoff_profile == "customer_pilot":
            gate_path = self._host._customer_intake_gate_path or CustomerIntakeGate.default_path()
            intake = CustomerIntakeGate.evaluate(gate_path)
            if not intake.ok:
                intake_blocked = True
                reason_text = "; ".join(intake.reasons) if intake.reasons else intake.status
                intake_issues.append(
                    ValidationIssue(
                        rule_id="AEROBIM-CUSTOMER-INTAKE",
                        severity=Severity.ERROR,
                        message=(f"Customer pilot intake blocked Shared-gate: {reason_text}"),
                        category=FindingCategory.IFC_VALIDATION,
                        source_id="customer-intake-gate",
                        evidence_refs=(f"intake:{gate_path.as_posix()}",),
                        origin="deterministic",
                    )
                )

        prioritized_issues = tuple(
            ensure_finding_provenance(
                replace(
                    issue,
                    priority=compute_issue_priority(issue, profile=self._host._priority_profile),
                ),
                tenant_id=request.tenant_id,
                project_id=request.project_id or request.project_name,
                revision=request.revision,
            )
            for issue in [*intake_issues, *advisory.reconciled_issues]
        )
        spatial_index = None
        if request.ifc_path is not None:
            validator = self._host._ifc_validator
            if isinstance(validator, IfcSpatialIndexProvider):
                spatial_index = validator.spatial_index_for(request.ifc_path)
        prioritized_issues = stamp_issues_with_spatial_location(
            prioritized_issues,
            spatial_index,
        )
        prioritized_issues = stamp_issues_with_fixture_norm(prioritized_issues)
        issues_with_remarks = tuple(
            self._host._remark_enricher().attach_remarks(prioritized_issues)
        )
        overlay_traces: list[dict[str, object]] = []
        may_overlay, overlay_trace, prepared_findings = self._evaluate_llm_overlay_gate(
            request, issues_with_remarks
        )
        if overlay_trace is not None:
            overlay_traces.append(overlay_trace)
        if may_overlay:
            # Only trusted corpus prefixes may authorize synthetic_public egress.
            allow_synth = _advisory_object_kind(request) == "public_fixture"
            issues_with_remarks, llm_advisory_capability = (
                self._host._remark_enricher().overlay_llm_remarks(
                    issues_with_remarks,
                    request_id=request.request_id,
                    allow_synthetic_public=allow_synth,
                    prepared_findings=prepared_findings,
                )
            )
        else:
            reason = (overlay_trace or {}).get("reason") or "hybrid_route_gate blocked"
            llm_advisory_capability = CapabilityStatus(
                CapabilityState.SKIPPED,
                f"llm advisory skipped ({reason}); advisory drafts only; never sets "
                "summary.passed; ai_generated requires expert confirmation",
            )

        # Records are not stored on the issue. The trace does not set summary.passed.
        # file_entries carries real sha256 from the upload layer when available;
        # empty on fixture/dev runs (package_id falls back to sha256(request_id)).
        _ev_records, _ev_provenances, _ev_summary = build_evidence_records(
            issues_with_remarks,
            request,
            signoff_profile=getattr(self._host, "_signoff_profile", "development"),
            priority_profile=getattr(self._host, "_priority_profile", "default"),
            file_entries=ingested.file_entries,
        )
        overlay_traces.append(_ev_summary)

        # Advisory findings never reach the counts, whatever severity they carry.
        severity_counts = deterministic_severity_counts(issues_with_remarks)
        error_count = severity_counts[Severity.ERROR]
        warning_count = severity_counts[Severity.WARNING]

        capabilities = self._host._build_capabilities(
            requirements=ingested.requirements,
            ifc_issues=deterministic.ifc_issues,
            ids_path=request.ids_path,
            ids_issues=deterministic.ids_issues,
            clash_capability=deterministic.clash_capability,
            drawing_sources=request.drawing_sources,
            drawing_annotation_count=ingested.raster_annotation_count,
            schema_issues=deterministic.schema_issues,
            ids_audit_issues=deterministic.ids_audit_issues,
            schema_request_id=deterministic.schema_request_id,
            norm_rule_packs=ingested.norm_pack_capability,
            section_pairing=deterministic.section_pairing_capability,
            dwg_dxf=ingested.cad_capability,
            mep_system_clash=deterministic.mep_capability,
            calculation_match=deterministic.calculation_match,
            quantity_capability=deterministic.quantity_capability,
            extraction_integrity=ingested.extraction_integrity,
            qualified_signature=deterministic.signature_capability,
            package_completeness=deterministic.package_completeness_capability,
            office_ingest=ingested.office_capability,
        )
        if request.ifc_path is None:
            skip_ifc = CapabilityStatus(
                CapabilityState.SKIPPED,
                "ifc_path omitted — document/partial package mode",
            )
            capabilities = replace(
                capabilities,
                ifc_validation=skip_ifc,
                ifc_schema=skip_ifc,
                unit_scale=CapabilityStatus(
                    CapabilityState.NOT_VERIFIED,
                    "ifc_path omitted — IFC unit scale not probed",
                ),
            )
        capabilities = replace(capabilities, llm_advisory=llm_advisory_capability)
        enforce_honesty_capabilities(capabilities)
        policy = build_signoff_policy(
            profile=self._host._signoff_profile,
            require_clash=self._host._require_clash,
            clash_affects_pass=self._host._clash_affects_pass,
            require_bsi_schema=self._host._require_bsi_schema,
            require_mep_system_clash=self._host._require_mep_system_clash,
        )
        # The fact goes to the policy; clash_affects_pass decides what it means.
        hard_clash_count = sum(
            1
            for clash in deterministic.clash_results
            if getattr(clash, "clash_type", "hard") != "clearance"
        )

        hitl_requires_review = any(
            bool(getattr(region, "hitl_required", False)) for region in ingested.drawing_regions
        ) or openrebar_requires_review(deterministic.reinforcement_provenance_issues)
        outcome = compute_package_outcome(
            error_count=error_count,
            warning_count=warning_count,
            capabilities=capabilities,
            intake_blocked=intake_blocked,
            hitl_requires_review=hitl_requires_review,
            hard_clash_count=hard_clash_count,
            policy=policy,
        )
        passed = summary_passed_from_outcome(outcome)

        # Soft Shared-gate honesty: soft-profile passed must not claim production verdict.
        soft_profile = policy.profile in SOFT_PROFILES
        authoritative = not (soft_profile and passed)

        report = ValidationReport(
            report_id=request.report_id_override or uuid4().hex,
            request_id=request.request_id,
            ifc_path=request.ifc_path,
            created_at=datetime.now(tz=UTC).isoformat(),
            requirements=ingested.requirements,
            issues=issues_with_remarks,
            summary=ValidationSummary(
                requirement_count=len(ingested.requirements),
                issue_count=len(issues_with_remarks),
                error_count=error_count,
                warning_count=warning_count,
                passed=passed,
                drawing_annotation_count=len(ingested.drawing_annotations),
                generated_remark_count=sum(
                    1 for issue in issues_with_remarks if issue.remark is not None
                ),
                authoritative=authoritative,
                outcome=outcome,
            ),
            drawing_annotations=ingested.drawing_annotations,
            drawing_assets=ingested.drawing_assets,
            clash_results=deterministic.clash_results,
            capabilities=capabilities,
            schema_validation_request_id=deterministic.schema_request_id,
            project_name=request.project_name,
            discipline=request.discipline,
            stage=request.stage,
            information_container_id=request.information_container_id,
            revision=request.revision,
            doc_status=request.doc_status,
            tenant_id=request.tenant_id,
            project_id=request.project_id,
            divergences=advisory.divergences,
            advisory_ids_draft=advisory.advisory_ids_draft,
            drawing_regions=ingested.drawing_regions,
            annotation_ifc_links=tuple(
                link.as_dict()
                for link in self._host._confirm_annotation_ifc_links(
                    ingested.annotation_ifc_links,
                    request.ifc_path,
                )
            ),
            tool_traces=tuple([*advisory.tool_traces, *overlay_traces]),
        )
        # HITL trail before report persist: never save a report without audit events
        # when regions require HITL. Orphan events on save failure are reconcilesable;
        # report-without-trail is a false-pass integrity hole (RT-ADV-HITL-TX).
        if self._host._review_event_store is not None:
            for event in review_events_for_hitl_regions(
                report_id=report.report_id,
                regions=ingested.drawing_regions,
                created_at=report.created_at,
            ):
                self._host._review_event_store.append(event)
        try:
            if persist:
                self._host._audit_report_store.save(report)
        except Exception:
            if self._host._review_event_store is not None:
                discard = getattr(self._host._review_event_store, "discard_report", None)
                if callable(discard):
                    discard(report.report_id)
            raise
        if persist:
            persisted_report = self._host._audit_report_store.get(report.report_id)
            return persisted_report or report
        return report
