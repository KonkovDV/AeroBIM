from __future__ import annotations

import os
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

from aerobim.application.services.analyze_orchestrators import (
    AdvisoryOrchestrator,
    DeterministicValidationOrchestrator,
    EvidenceAssembler,
    IngestionBundle,
    IngestionOrchestrator,
)
from aerobim.application.services.capability_matrix import build_report_capabilities
from aerobim.application.services.capability_policy import apply_demo_scope_honesty
from aerobim.application.services.clash_detection_runner import ClashDetectionRunner
from aerobim.application.services.compliance_agent_orchestrator import (
    ComplianceAgentOrchestrator,
)
from aerobim.application.services.cross_document_contradictions import (
    CrossDocumentContradictionDetector,
)
from aerobim.application.services.determinism_gate import DeterminismGate
from aerobim.application.services.document_reading import PackageDocumentReader
from aerobim.application.services.drawing_annotation_validation import (
    DrawingAnnotationValidator,
)
from aerobim.application.services.drawing_ifc_consistency import IfcWallWidthExtractorPort
from aerobim.application.services.extraction_integrity_probe import probe_extraction_integrity
from aerobim.application.services.hybrid_route_gate import HybridRouteGate
from aerobim.application.services.ids_compliance_runner import IdsComplianceRunner
from aerobim.application.services.mark_consistency import MarkConsistencyService
from aerobim.application.services.mep_scope_probe import MepScopeProbe
from aerobim.application.services.package_ingestion import PackageIngestionService
from aerobim.application.services.remark_enricher import RemarkEnricher
from aerobim.application.services.signature_audit_runner import SignatureAuditRunner
from aerobim.core.config.signoff_profiles import CUSTOMER_HARD_PROFILES, HONEST_SCOPE_PROFILES
from aerobim.domain.annotation_ifc_matching import AnnotationIfcLink
from aerobim.domain.architecture import Contour
from aerobim.domain.llm_advisory import LlmProvider
from aerobim.domain.mep import MepSystemGraphProvider
from aerobim.domain.mep_aabb import MepAabbPairFilter
from aerobim.domain.models import (
    CapabilityStatus,
    DrawingSource,
    ParsedRequirement,
    ReportCapabilities,
    Severity,
    ToleranceConfig,
    ValidationIssue,
    ValidationReport,
    ValidationRequest,
)
from aerobim.domain.package_trace import PackageTraceCollector
from aerobim.domain.ports import (
    AuditReportStore,
    BsiValidationService,
    CadModelIngestor,
    ClashDetector,
    DocumentSignatureAuditor,
    DrawingAnalyzer,
    ExternalEvidenceVerifier,
    ExtractionIntegritySignalProducer,
    IdsDocumentAuditor,
    IdsValidator,
    IfcSchemaValidator,
    IfcSpaceInventoryExtractor,
    IfcSpatialIndexProvider,
    IfcValidator,
    LoadEvidenceVerifier,
    LogicConsistencyAnalyzer,
    MarkedElementReader,
    ModelReadingProbe,
    MultimodalDrawingPipeline,
    NarrativeRuleSynthesizer,
    NormRulePackLoader,
    OfficeDocumentIngestor,
    PackageInventoryLoader,
    PdfTextReader,
    QuantityConsistencyChecker,
    RasterDrawingAnalyzer,
    RemarkGenerator,
    RequirementExtractor,
    ReviewEventStore,
    SectionDiffAnalyzer,
)


class _NullExternalEvidenceVerifier:
    def verify(self, request: ValidationRequest) -> list[ValidationIssue]:
        return []


class AnalyzeProjectPackageUseCase:
    def __init__(
        self,
        requirement_extractor: RequirementExtractor,
        narrative_rule_synthesizer: NarrativeRuleSynthesizer,
        drawing_analyzer: DrawingAnalyzer,
        ifc_validator: IfcValidator,
        remark_generator: RemarkGenerator,
        audit_report_store: AuditReportStore,
        ids_validator: IdsValidator | None = None,
        raster_drawing_analyzer: RasterDrawingAnalyzer | None = None,
        tolerance: ToleranceConfig | None = None,
        clash_detector: ClashDetector | None = None,
        cross_doc_severity: str = "warning",
        priority_profile: str = "default",
        external_evidence_verifier: ExternalEvidenceVerifier | None = None,
        clash_affects_pass: bool = False,
        require_clash: bool = False,
        require_bsi_schema: bool = False,
        require_mep_system_clash: bool = False,
        signoff_profile: str = "development",
        ifc_schema_validator: IfcSchemaValidator | None = None,
        ids_document_auditor: IdsDocumentAuditor | None = None,
        bsi_validation_service: BsiValidationService | None = None,
        norm_rule_pack_loader: NormRulePackLoader | None = None,
        section_diff_analyzer: SectionDiffAnalyzer | None = None,
        default_norm_rule_pack_path: Path | None = None,
        cad_model_ingestor: CadModelIngestor | None = None,
        office_document_ingestor: OfficeDocumentIngestor | None = None,
        pdf_text_reader: PdfTextReader | None = None,
        mep_system_graph_provider: MepSystemGraphProvider | None = None,
        determinism_gate: DeterminismGate | None = None,
        advisory_issues: Sequence[ValidationIssue] | None = None,
        quantity_consistency_checker: QuantityConsistencyChecker | None = None,
        load_evidence_verifier: LoadEvidenceVerifier | None = None,
        logic_consistency_analyzer: LogicConsistencyAnalyzer | None = None,
        multimodal_drawing_pipeline: MultimodalDrawingPipeline | None = None,
        compliance_agent: ComplianceAgentOrchestrator | None = None,
        review_event_store: ReviewEventStore | None = None,
        customer_intake_gate_path: Path | None = None,
        mep_federated_scope_path: Path | None = None,
        mep_aabb_pair_filter: MepAabbPairFilter | None = None,
        mep_aabb_filter_enabled: bool = True,
        extraction_integrity_producer: ExtractionIntegritySignalProducer | None = None,
        hybrid_route_gate: HybridRouteGate | None = None,
        document_signature_auditor: DocumentSignatureAuditor | None = None,
        package_inventory_loader: PackageInventoryLoader | None = None,
        llm_advisory_provider: LlmProvider | None = None,
        remark_locale: str = "ru",
        llm_advisory_max_issues: int = 32,
        llm_max_concurrent: int = 4,
        space_efficiency_advisory_enabled: bool = True,
        space_inventory_extractor: IfcSpaceInventoryExtractor | None = None,
        wall_width_extractor: IfcWallWidthExtractorPort | None = None,
        marked_element_reader: MarkedElementReader | None = None,
        model_reading_probe: ModelReadingProbe | None = None,
    ) -> None:
        self._requirement_extractor = requirement_extractor
        self._narrative_rule_synthesizer = narrative_rule_synthesizer
        self._drawing_analyzer = drawing_analyzer
        self._ifc_validator = ifc_validator
        self._ids_validator = ids_validator
        self._raster_drawing_analyzer = raster_drawing_analyzer
        self._remark_generator = remark_generator
        self._audit_report_store = audit_report_store
        self._tolerance = tolerance or ToleranceConfig()
        self._clash_detector = clash_detector
        self._clash_affects_pass = clash_affects_pass
        self._require_clash = require_clash
        self._require_bsi_schema = require_bsi_schema
        self._require_mep_system_clash = require_mep_system_clash
        self._signoff_profile = signoff_profile
        _valid_severities = {"error", "warning", "info"}
        # Hard profiles always escalate cross-doc contradictions to ERROR (RTATOM-G05).
        hard_profile = signoff_profile in CUSTOMER_HARD_PROFILES
        demo_profile = signoff_profile in HONEST_SCOPE_PROFILES
        effective_cross_doc = "error" if hard_profile or demo_profile else cross_doc_severity
        self._cross_doc_severity = Severity(
            effective_cross_doc if effective_cross_doc in _valid_severities else "warning"
        )
        self._hard_signoff_profile = hard_profile
        self._priority_profile = (
            priority_profile if priority_profile in {"default", "pilot"} else "default"
        )
        self._external_evidence_verifier = (
            external_evidence_verifier or _NullExternalEvidenceVerifier()
        )
        self._ifc_schema_validator = ifc_schema_validator
        self._ids_document_auditor = ids_document_auditor
        self._bsi_validation_service = bsi_validation_service
        self._norm_rule_pack_loader = norm_rule_pack_loader
        self._section_diff_analyzer = section_diff_analyzer
        self._default_norm_rule_pack_path = default_norm_rule_pack_path
        self._cad_model_ingestor = cad_model_ingestor
        self._office_document_ingestor = office_document_ingestor
        self._pdf_text_reader = pdf_text_reader
        self._mep_system_graph_provider = mep_system_graph_provider
        self._determinism_gate = determinism_gate or DeterminismGate()
        self._advisory_issues = tuple(advisory_issues or ())
        self._quantity_consistency_checker = quantity_consistency_checker
        self._load_evidence_verifier = load_evidence_verifier
        self._logic_consistency_analyzer = logic_consistency_analyzer
        self._multimodal_drawing_pipeline = multimodal_drawing_pipeline
        self._compliance_agent = compliance_agent
        self._review_event_store = review_event_store
        self._customer_intake_gate_path = customer_intake_gate_path
        self._mep_federated_scope_path = mep_federated_scope_path
        self._mep_aabb_pair_filter = mep_aabb_pair_filter
        self._mep_aabb_filter_enabled = mep_aabb_filter_enabled
        self._extraction_integrity_producer = extraction_integrity_producer
        self._hybrid_route_gate = hybrid_route_gate
        self._document_signature_auditor = document_signature_auditor
        self._package_inventory_loader = package_inventory_loader
        self._llm_advisory_provider = llm_advisory_provider
        self._remark_locale = (
            "en" if (remark_locale or "ru").strip().lower().startswith("en") else "ru"
        )
        self._llm_advisory_max_issues = max(0, int(llm_advisory_max_issues))
        self._llm_max_concurrent = max(1, min(int(llm_max_concurrent), 10))
        self._space_efficiency_advisory_enabled = bool(space_efficiency_advisory_enabled)
        self._space_inventory_extractor = space_inventory_extractor
        self._wall_width_extractor = wall_width_extractor
        self._mark_consistency = MarkConsistencyService(marked_element_reader)
        self._model_reading_probe = model_reading_probe
        self._package_trace_collector = None
        self._ingestion = IngestionOrchestrator(self)
        self._deterministic = DeterministicValidationOrchestrator(self)
        self._advisory = AdvisoryOrchestrator(self)
        self._evidence = EvidenceAssembler(self)

    def _clash_runner(self) -> ClashDetectionRunner:
        return ClashDetectionRunner(
            clash_detector=self._clash_detector,
            require_clash=self._require_clash,
            clash_affects_pass=self._clash_affects_pass,
            signoff_profile=self._signoff_profile,
            require_bsi_schema=self._require_bsi_schema,
            require_mep_system_clash=self._require_mep_system_clash,
            quantity_consistency_checker=self._quantity_consistency_checker,
            load_evidence_verifier=self._load_evidence_verifier,
            logic_consistency_analyzer=self._logic_consistency_analyzer,
        )

    def _ids_runner(self) -> IdsComplianceRunner:
        return IdsComplianceRunner(
            ids_validator=self._ids_validator,
            ids_document_auditor=self._ids_document_auditor,
            ifc_schema_validator=self._ifc_schema_validator,
            bsi_validation_service=self._bsi_validation_service,
            section_diff_analyzer=self._section_diff_analyzer,
            require_bsi_schema=self._require_bsi_schema,
        )

    def _signature_runner(self) -> SignatureAuditRunner:
        return SignatureAuditRunner(
            document_signature_auditor=self._document_signature_auditor,
            package_inventory_loader=self._package_inventory_loader,
        )

    def _remark_enricher(self) -> RemarkEnricher:
        return RemarkEnricher(
            remark_generator=self._remark_generator,
            llm_advisory_provider=self._llm_advisory_provider,
            remark_locale=self._remark_locale,
            llm_advisory_max_issues=self._llm_advisory_max_issues,
            llm_max_concurrent=self._llm_max_concurrent,
        )

    def execute(self, request: ValidationRequest) -> ValidationReport:
        collector: PackageTraceCollector | None = self._package_trace_collector
        if collector is None:
            collector = PackageTraceCollector(enforce_timeouts=bool(self._hard_signoff_profile))
        with collector.span(Contour.INGESTION):
            ingested = self._ingestion.run(request)
        request = ingested.request
        if ingested.composition.empty:
            raise ValueError(
                "No requirements were extracted or synthesized from the provided sources"
            )
        with collector.span(Contour.DETERMINISTIC_VALIDATION):
            deterministic = self._deterministic.run(request, ingested)
        with collector.span(Contour.AI_ADVISORY):
            advisory = self._advisory.run(request, deterministic, ingested)
        with collector.span(Contour.EVIDENCE_REPORTING):
            report = self._evidence.assemble(
                request, ingested, deterministic, advisory, persist=False
            )
        nested = dict(deterministic.stage_ms or {})

        def _ms(value: object) -> int | None:
            if isinstance(value, bool) or value is None:
                return None
            if isinstance(value, int):
                return value
            if isinstance(value, float):
                return int(value)
            if isinstance(value, str):
                try:
                    return int(float(value))
                except ValueError:
                    return None
            return None

        stage_ms: dict[str, int | None] = {
            "ingest": _ms(collector.elapsed(Contour.INGESTION) * 1000),
            "ifc": _ms(nested.get("ifc")),
            "ids": _ms(nested.get("ids")),
            "drawing": _ms(nested.get("drawing")),
            "cross-doc": _ms(nested.get("cross-doc")),
            "clash": _ms(nested.get("clash")),
            "advisory": _ms(collector.elapsed(Contour.AI_ADVISORY) * 1000),
            "report": _ms(collector.elapsed(Contour.EVIDENCE_REPORTING) * 1000),
        }
        from aerobim.domain.run_passport import (
            build_run_passport,
            passport_trace,
        )

        sources = self._passport_sources(request, ingested)
        git_sha = (os.environ.get("AEROBIM_GIT_SHA") or os.environ.get("GITHUB_SHA") or "").strip()
        passport = build_run_passport(
            sources=sources,
            stage_timings_ms=stage_ms,
            report_id=report.report_id,
            git_sha=git_sha,
            rules_version="deterministic-engine",
            timing_basis="wall_clock_plus_nested",
        )
        report = replace(
            report,
            tool_traces=(*report.tool_traces, passport_trace(passport)),
        )
        self._audit_report_store.save(report)
        # Filesystem persist rewrites PDF asset ids (drawing-001 → drawing-001-page-001).
        # Callers (demo seed, GET /v1/reports) must see the stored identity.
        persisted = self._audit_report_store.get(report.report_id)
        return persisted or report

    def _passport_sources(
        self, request: ValidationRequest, ingested: IngestionBundle
    ) -> list[dict[str, object]]:
        from aerobim.domain.run_passport import SPF_CAP_BYTES

        sources: list[dict[str, object]] = []
        unread = {
            document.source.path: document.reading.reason
            for document in ingested.documents
            if document.unread and document.reading is not None
        }

        def _add_document(path: Path) -> None:
            if path in unread:
                _add(path.name, disposition="rejected", reason=unread[path])
            else:
                _add(path.name)

        def _add(
            name: str,
            *,
            size: int | None = None,
            disposition: str | None = None,
            reason: str | None = None,
        ) -> None:
            row: dict[str, object] = {"name": Path(str(name)).name}
            if size is not None:
                row["size_bytes"] = size
            if disposition is not None:
                row["disposition"] = disposition
            if reason is not None:
                row["reason"] = reason
            sources.append(row)

        if request.ifc_path is not None:
            size = request.ifc_path.stat().st_size if request.ifc_path.exists() else None
            extra: dict[str, object] = {}
            if size is not None and size > SPF_CAP_BYTES:
                extra["disposition"] = "read"
                extra["reason"] = "opened on disk (RocksDB); over SPF RAM cap; not a silent skip"
            _add(request.ifc_path.name, size=size, **extra)  # type: ignore[arg-type]
        elif (composition := getattr(ingested, "composition", None)) and composition.model_unread:
            _add(
                composition.model_name,
                disposition="rejected",
                reason=composition.model_unread.reason,
            )
        if request.ids_path is not None:
            _add(request.ids_path.name)
        req_src = request.requirement_source
        if req_src.path is not None:
            _add_document(req_src.path)
        elif (req_src.text or "").strip():
            _add("requirement.inline.txt", disposition="read", reason="inline text ingested")
        if request.technical_spec_source is not None:
            spec = request.technical_spec_source
            if spec.path is not None:
                _add_document(spec.path)
            elif (spec.text or "").strip():
                _add("technical-spec.inline.txt", disposition="read", reason="inline text ingested")
        if request.calculation_source is not None:
            calc = request.calculation_source
            if calc.path is not None:
                _add_document(calc.path)
            elif (calc.text or "").strip():
                _add("calculation.inline.txt", disposition="read", reason="inline text ingested")
        for other in request.other_documents:
            if other.path is not None:
                _add_document(other.path)
        rejected_drawings = {
            (issue.source_id or "")
            for issue in getattr(ingested, "raster_issues", ())
            if getattr(issue, "source_id", None)
        }
        for drawing in request.drawing_sources:
            name = drawing.path.name if drawing.path is not None else (drawing.format or "drawing")
            if drawing.path is not None and drawing.path in unread:
                _add_document(drawing.path)
            elif drawing.path is not None and str(drawing.path) in rejected_drawings:
                _add(str(name), disposition="rejected", reason="drawing ingest failed")
            elif (drawing.text or "").strip() and drawing.path is None:
                _add(str(name), disposition="read", reason="inline drawing text ingested")
            else:
                _add(str(name))
        for pack in request.norm_rule_pack_paths:
            _add(pack.name)
        return sources

    def _cross_doc_detector(self) -> CrossDocumentContradictionDetector:
        # Built on demand: tests construct partial instances and mutate _tolerance.
        return CrossDocumentContradictionDetector(
            self._tolerance,
            getattr(self, "_cross_doc_severity", Severity.WARNING),
        )

    def _annotation_validator(self) -> DrawingAnnotationValidator:
        return DrawingAnnotationValidator(self._tolerance)

    def _mep_probe(self) -> MepScopeProbe:
        return MepScopeProbe(
            self._mep_system_graph_provider,
            self._mep_federated_scope_path,
            self._repo_root,
            aabb_filter=self._mep_aabb_pair_filter,
            aabb_filter_enabled=self._mep_aabb_filter_enabled,
        )

    def _document_reader(self) -> PackageDocumentReader:
        # Built on demand for the same reason as the ingestion service.
        return PackageDocumentReader(
            requirement_extractor=self._requirement_extractor,
            narrative_rule_synthesizer=self._narrative_rule_synthesizer,
            office_document_ingestor=self._office_document_ingestor,
            pdf_text_reader=self._pdf_text_reader,
        )

    def _ingestion_service(self) -> PackageIngestionService:
        # Built on demand: tests monkeypatch injected ports after construction.
        return PackageIngestionService(
            drawing_analyzer=self._drawing_analyzer,
            raster_drawing_analyzer=self._raster_drawing_analyzer,
            multimodal_drawing_pipeline=self._multimodal_drawing_pipeline,
            cad_model_ingestor=self._cad_model_ingestor,
            norm_rule_pack_loader=self._norm_rule_pack_loader,
            default_norm_rule_pack_path=self._default_norm_rule_pack_path,
        )

    def _repo_root(self) -> Path:
        # use_cases → application → aerobim → src → backend → repo
        return Path(__file__).resolve().parents[5]

    def _build_capabilities(
        self,
        *,
        requirements: Sequence[ParsedRequirement],
        ifc_issues: Sequence[ValidationIssue],
        ids_path: Path | None,
        ids_issues: Sequence[ValidationIssue],
        clash_capability: CapabilityStatus,
        drawing_sources: Sequence[DrawingSource],
        drawing_annotation_count: int = 0,
        schema_issues: Sequence[ValidationIssue] = (),
        ids_audit_issues: Sequence[ValidationIssue] = (),
        schema_request_id: str | None = None,
        norm_rule_packs: CapabilityStatus | None = None,
        section_pairing: CapabilityStatus | None = None,
        dwg_dxf: CapabilityStatus | None = None,
        mep_system_clash: CapabilityStatus | None = None,
        calculation_match: CapabilityStatus | None = None,
        quantity_capability: CapabilityStatus | None = None,
        extraction_integrity: CapabilityStatus | None = None,
        qualified_signature: CapabilityStatus | None = None,
        package_completeness: CapabilityStatus | None = None,
        office_ingest: CapabilityStatus | None = None,
    ) -> ReportCapabilities:
        assembled = build_report_capabilities(
            requirements=requirements,
            ifc_issues=ifc_issues,
            ids_path=ids_path,
            ids_issues=ids_issues,
            clash_capability=clash_capability,
            drawing_sources=drawing_sources,
            drawing_annotation_count=drawing_annotation_count,
            schema_issues=schema_issues,
            ids_audit_issues=ids_audit_issues,
            schema_request_id=schema_request_id,
            norm_rule_packs=norm_rule_packs,
            section_pairing=section_pairing,
            dwg_dxf=dwg_dxf,
            mep_system_clash=mep_system_clash,
            calculation_match=calculation_match,
            quantity_capability=quantity_capability,
            extraction_integrity=extraction_integrity,
            qualified_signature=qualified_signature,
            package_completeness=package_completeness,
            office_ingest=office_ingest,
            ids_validator_configured=self._ids_validator is not None,
            ifc_schema_validator_configured=self._ifc_schema_validator is not None,
            require_bsi_schema=self._require_bsi_schema,
            raster_analyzer_configured=self._raster_drawing_analyzer is not None,
        )
        if self._signoff_profile in HONEST_SCOPE_PROFILES:
            return apply_demo_scope_honesty(assembled, profile=self._signoff_profile)
        return assembled

    def _probe_extraction_integrity(self, request: ValidationRequest) -> CapabilityStatus:
        return probe_extraction_integrity(
            self._extraction_integrity_producer,
            request.drawing_sources,
        )

    def _confirm_annotation_ifc_links(
        self,
        links: Sequence[AnnotationIfcLink],
        ifc_path: Path | None,
    ) -> tuple[AnnotationIfcLink, ...]:
        """Presence-check claimed annotation GUIDs against IFC spatial index."""

        from aerobim.domain.annotation_ifc_matching import confirm_annotation_ifc_links

        if not links or ifc_path is None:
            return ()
        validator = self._ifc_validator
        if isinstance(validator, IfcSpatialIndexProvider):
            index = validator.spatial_index_for(ifc_path)
        else:
            index = None
        return tuple(confirm_annotation_ifc_links(links, index))
