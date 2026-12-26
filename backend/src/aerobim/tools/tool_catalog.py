"""Catalog of operator CLI tools."""

from __future__ import annotations

from typing import Final

EVALUATE_TOOLS: Final[tuple[str, ...]] = (
    "evaluate_detection_precision",
    "evaluate_drawing_advisory_grounding",
    "evaluate_extraction",
    "evaluate_ifc_qa",
    "evaluate_llm_extraction",
    "evaluate_ranking_quality",
    "evaluate_region_detection",
)

EXPORT_TOOLS: Final[tuple[str, ...]] = (
    "export_api_contract_summary",
    "export_check_coverage",
    "export_detections_from_report",
    "export_drawing_contour",
    "export_evidence_bundle",
    "export_finding_revision_delta",
    "export_gni_anonymization_pin",
    "export_hybrid_route_matrix",
    "export_ids_fail_closed_gate",
    "export_ifc_release_matrix",
    "export_information_takeoff",
    "export_moexp_ids_coverage",
    "export_public_ids_pack_coverage",
    "export_release_attestation",
    "export_runtime_baseline",
    "export_samples_manifest",
    "export_sarif",
    "export_solihin_rule_classes",
    "export_stale_norm_scan",
)

CORE_OPERATOR_TOOLS: Final[tuple[str, ...]] = (
    "benchmark_project_package",
    "check_folder",
    "check_local_launch",
    "check_release_agreement_gate",
    "demo_package",
    "mcp_server",
    "run_vertical_slice",
    "run_demo_vertical_slice",
    "run_demo_ifc_acceptance_gate",
    "run_review_stand",
    "validate_dwg_toolchain",
    "verify_bcf_t2_evidence",
    "verify_bcf_structural_handoff",
    "verify_evidence_bundle",
    "compose_advisory_remark",
    "validate_customer_intake_gate",
    "measure_package_sla",
    "offline_bundle",
    "seed_smoke_report",
)


def catalog() -> dict[str, tuple[str, ...]]:
    return {
        "core": CORE_OPERATOR_TOOLS,
        "evaluate": EVALUATE_TOOLS,
        "export": EXPORT_TOOLS,
    }


def active_tools() -> tuple[str, ...]:
    """Operator-facing tools kept in the active catalog."""

    return CORE_OPERATOR_TOOLS + EVALUATE_TOOLS + EXPORT_TOOLS
