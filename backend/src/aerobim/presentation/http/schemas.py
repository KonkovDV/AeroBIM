"""Pydantic request schemas for the HTTP API (extracted from api.py)."""

from __future__ import annotations

import json
from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class ValidateIfcRequest(BaseModel):
    request_id: str | None = None
    ifc_path: str = Field(max_length=2048)
    requirement_text: str = Field(default="", max_length=50_000)
    requirement_path: str | None = Field(default=None, max_length=2048)
    ids_path: str | None = Field(default=None, max_length=2048)
    project_name: str | None = Field(default=None, max_length=256)
    discipline: str | None = Field(default=None, max_length=128)
    stage: str | None = Field(default=None, max_length=64)
    information_container_id: str | None = Field(default=None, max_length=256)
    revision: str | None = Field(default=None, max_length=64)
    doc_status: Literal["WIP", "Shared", "Published", "Archived"] | None = None


BoundedStoragePath = Annotated[str, Field(max_length=2048)]

# A package may list many drawing paths. 64 forced the caller to merge pages
# before the request. 512 is the path cap. Each drawing text is still capped
# at 50_000. The sum stays at the old 64×50_000 budget, so a long list of
# paths is allowed and a wall of pasted text is not.
MAX_PACKAGE_DRAWINGS = 512
MAX_PACKAGE_DOCUMENTS = 64
MAX_PACKAGE_DRAWING_TEXT_CHARS = 64 * 50_000

_MAX_RULE_DIFF_KEYS = 64
_MAX_RULE_DIFF_JSON_CHARS = 32_768


class DrawingPayload(BaseModel):
    text: str = Field(default="", max_length=50_000)
    path: str | None = Field(default=None, max_length=2048)
    sheet_id: str | None = Field(default=None, max_length=128)
    format: str | None = Field(default=None, max_length=32)


class AnalyzeProjectPackageRequest(BaseModel):
    request_id: str | None = None
    ifc_path: str | None = Field(
        default=None,
        max_length=2048,
        description=(
            "IFC model path. Omit for document/partial package mode "
            "(drawings, ТЧ, calculations, package inventory). IFC capabilities SKIPPED."
        ),
    )
    requirement_text: str = Field(default="", max_length=50_000)
    requirement_path: str | None = Field(default=None, max_length=2048)
    ids_path: str | None = Field(default=None, max_length=2048)
    technical_spec_text: str = Field(default="", max_length=50_000)
    technical_spec_path: str | None = Field(default=None, max_length=2048)
    calculation_text: str = Field(default="", max_length=50_000)
    calculation_path: str | None = Field(default=None, max_length=2048)
    document_paths: list[BoundedStoragePath] = Field(
        default_factory=list,
        max_length=MAX_PACKAGE_DOCUMENTS,
        description=(
            "Further Word, Excel, PDF and text files of the package: schedules, room lists, "
            "explanatory notes. Read in full, in addition to the three named documents."
        ),
    )
    drawings: list[DrawingPayload] = Field(
        default_factory=list,
        max_length=MAX_PACKAGE_DRAWINGS,
    )
    norm_rule_pack_paths: list[BoundedStoragePath] = Field(default_factory=list, max_length=16)
    pd_section_path: str | None = Field(default=None, max_length=2048)
    rd_section_path: str | None = Field(default=None, max_length=2048)
    reinforcement_report_path: str | None = Field(default=None, max_length=2048)
    reinforcement_handoff_path: str | None = Field(default=None, max_length=2048)
    reinforcement_source_digest: str | None = Field(default=None, max_length=128)
    reinforcement_waste_warning_threshold_percent: float | None = Field(
        default=None,
        ge=0,
        le=100,
    )
    reinforcement_provenance_mode: Literal["advisory", "enforced"] = "advisory"
    project_name: str | None = Field(default=None, max_length=256)
    discipline: str | None = Field(default=None, max_length=128)
    stage: str | None = Field(default=None, max_length=64)
    information_container_id: str | None = Field(default=None, max_length=256)
    revision: str | None = Field(default=None, max_length=64)
    doc_status: Literal["WIP", "Shared", "Published", "Archived"] | None = None
    tenant_id: str | None = Field(default=None, max_length=128)
    project_id: str | None = Field(default=None, max_length=256)

    @model_validator(mode="after")
    def _bound_drawing_text(self) -> AnalyzeProjectPackageRequest:
        total = sum(len(item.text) for item in self.drawings)
        if total > MAX_PACKAGE_DRAWING_TEXT_CHARS:
            raise ValueError("drawings text exceeds the album budget")
        return self


class OpenRebarDigestRequest(BaseModel):
    reinforcement_report_path: str = Field(max_length=2048)


class PushBcfApiRequest(BaseModel):
    project_id: str | None = Field(
        default=None,
        max_length=128,
        description="BCF API project id; defaults to AEROBIM_BCF_API_PROJECT_ID",
    )


class ReviewEventRequest(BaseModel):
    event_type: Literal[
        "opened",
        "accepted",
        "rejected",
        "edited_remark",
        "edited",
        "triaged",
        "norm_rule_proposed",
        "norm_rule_edited",
        "drawing_region_escalated",
        "escalated",
        "waived",
        "superseded",
    ]
    issue_rule_id: str | None = Field(default=None, max_length=256)
    actor: str | None = Field(
        default=None,
        max_length=128,
        description="Ignored. HITL actor is taken from the bound principal (F-04).",
    )
    note: str | None = Field(default=None, max_length=2000)
    latency_ms: int | None = Field(default=None, ge=0, le=86_400_000)
    previous_state: str | None = Field(default=None, max_length=64)
    finding_id: str | None = Field(default=None, max_length=64)
    idempotency_key: str | None = Field(default=None, max_length=128)
    expected_review_version: int | None = Field(default=None, ge=0, le=1_000_000)


class NormRuleHitlEventRequest(BaseModel):
    event_type: Literal["norm_rule_proposed", "norm_rule_edited"]
    base_pack_path: str = Field(min_length=1, max_length=512)
    rule_diff: dict[str, object]
    proposed_by: str | None = Field(default=None, max_length=128)
    target_approval_status: Literal["synthetic", "draft", "customer_approved"] | None = None
    approval_ref: str | None = Field(default=None, max_length=512)
    report_id: str | None = Field(default=None, max_length=64)

    @field_validator("rule_diff")
    @classmethod
    def _bound_rule_diff(cls, value: dict[str, object]) -> dict[str, object]:
        if len(value) > _MAX_RULE_DIFF_KEYS:
            raise ValueError("rule_diff exceeds key limit")
        try:
            blob = json.dumps(value, ensure_ascii=False)
        except TypeError as exc:
            raise ValueError("rule_diff must be JSON-serializable") from exc
        if len(blob) > _MAX_RULE_DIFF_JSON_CHARS:
            raise ValueError("rule_diff exceeds size limit")
        return value


# --- /v1/system/capabilities response contract (schema_version 1.3.0) ------
# Strict response models so the OpenAPI document describes the honesty
# surface field-by-field instead of a bare object. Field semantics live in
# ``aerobim.domain.system_capabilities``; forbidden OK-states stay enforced
# by ``enforce_honesty_capabilities`` — the schema documents, never relaxes.


class HonestyCapabilityStatus(BaseModel):
    """Mirror of domain ``CapabilityStatus`` (asdict serialization)."""

    status: str
    reason: str | None = None
    external_ref: str | None = None


class DirectionContract(BaseModel):
    """Mirror of ``capability_contract`` entries (DWG/MEP/calc/BCF→CDE)."""

    capability: str
    status: str
    evidence_level: str
    affects_pass: bool
    reason: str
    dependencies: list[str]
    claim_boundary: str
    evidence_refs: list[str]


class HonestyCapabilities(BaseModel):
    dwg_dxf: HonestyCapabilityStatus
    cv_human_level: HonestyCapabilityStatus
    mep_system_clash: HonestyCapabilityStatus
    calculation_match: HonestyCapabilityStatus
    calculation_correctness: HonestyCapabilityStatus


class BcfT2Status(BaseModel):
    status: str
    ladder_tier: str
    raw_status: str
    claim_allowed: bool
    required_files: list[str]
    present_files: list[str]
    source: str | None = None
    reason: str


class AuthBffStatus(BaseModel):
    status: str
    design: str
    dev_proxy: str
    phase_2_stubs: str | None = None
    phase_2_5_pkce: str | None = None
    phase_3_pending: str | None = None
    phase_3_lab: str | None = None


class CustomerIntakeGateSnapshot(BaseModel):
    """Intake snapshot on ``GET /v1/system/capabilities``.

    ``customer_go`` is part of the response. The model accepts only false.
    """

    status: str
    claim_level: str
    true_gates: list[str]
    checkpoint: str
    go_kind: str
    customer_go: Literal[False]
    source: str | None = None


class IssueRemarkPublic(BaseModel):
    """Shape of ``ValidationIssue.remark`` in analyze/report HTTP payloads.

    When ``ai_generated`` is true, egress must carry ``content_marking`` so CDE
    consumers can distinguish model drafts from template remarks (RT-027).
    """

    title: str
    body: str
    ai_generated: bool = False
    expert_confirmation_required: bool = False
    content_marking: str | None = Field(
        default=None,
        description=(
            "Present when ai_generated; value "
            "'ai_generated=true;expert_confirmation_required=true'. "
            "Same string is written into BCF topic description provenance."
        ),
    )
    claim_boundary: str | None = None
    provider: str | None = None
    model: str | None = None
    prompt_version: str | None = None
    evidence_refs: list[str] = Field(default_factory=list)


class LlmAdvisoryCapability(BaseModel):
    """Honesty surface for advisory LLM (verdict-neutral)."""

    status: str
    advisory_only: bool = True
    affects_summary_passed: bool = False
    customer_data_default: str = "deny"
    providers_mock_tested: list[str] = []
    local_profile: str | None = None
    studio_profile: str | None = None
    cloud_max_status: str = "NOT_VERIFIED"
    requires_model_revision: bool = False
    claim_boundary: str
    remark_shape: IssueRemarkPublic | None = Field(
        default=None,
        description="Documented shape of issue.remark on analyze/report JSON payloads.",
    )
    content_marking_egress: dict[str, str] | None = Field(
        default=None,
        description="Where AI content marking appears on HTTP and BCF export boundaries.",
    )


class SystemCapabilitiesResponse(BaseModel):
    """Full 1.3.0 payload of ``GET /v1/system/capabilities``."""

    artifact_type: Literal["system_capabilities"]
    schema_version: str
    claim_boundary: dict[str, str]
    honesty: HonestyCapabilities
    direction_contracts: list[DirectionContract]
    bcf_t2: BcfT2Status
    mep_intake: dict[str, object]
    auth_bff: AuthBffStatus
    customer_intake_gate: CustomerIntakeGateSnapshot
    customer_channel_answers: dict[str, object] = Field(
        title="Customer channel answers",
        description=(
            "appointing-party questionnaire answers (2026-08-25). "
            "Share received is not a hashed pack. "
            "closes_rt001/002/003 stay false. No NDA locator on this surface."
        ),
    )
    llm_advisory: LlmAdvisoryCapability
    forbidden_ok_states: dict[str, list[str]]
    forbidden_claim_phrases: list[str]
    notes: list[str]
