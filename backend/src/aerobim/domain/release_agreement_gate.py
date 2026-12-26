"""Fail-closed release gate for dual-rater adjudication agreement (RTA Audit 1.3).

Ensures release qualification cannot silently pass without a verified
``adjudicator_agreement`` artifact meeting minimum Cohen's kappa,
Krippendorff's alpha, Gwet's AC1, rater count, and paired sample size.

Publishable accuracy claims additionally require ``corpus_kind="customer_labeled"``
and at least 100 paired items. Absence always blocks.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final, Literal

_SHA256_RE: Final = re.compile(r"^[0-9a-fA-F]{64}$")
_MIN_PUBLISHABLE_PAIRED: Final = 100
_CLAIM_BOUNDARY: Final = (
    "agreement gate checks dual-rater reliability only; publishable_claim requires "
    "corpus_kind=customer_labeled and paired_items>=100"
)


@dataclass(frozen=True)
class ReleaseAgreementPolicy:
    """Minimum inter-rater reliability thresholds for release promotion."""

    min_kappa: float = 0.60
    min_alpha: float = 0.67
    min_ac1: float = 0.60
    min_paired_items: int = 50
    min_adjudicators: int = 2
    require_customer_corpus: bool = False


_DEFAULT_POLICY: Final = ReleaseAgreementPolicy()


@dataclass(frozen=True)
class ReleaseAgreementGateResult:
    """Outcome of checking an adjudication-agreement artifact against policy."""

    allowed: bool
    status: Literal["PASSED", "BLOCKED"]
    reasons: tuple[str, ...]
    metrics: dict[str, object]
    corpus_kind: str
    publishable_claim: bool
    claim_boundary: str = _CLAIM_BOUNDARY

    def to_dict(self) -> dict[str, object]:
        return {
            "artifact_type": "release_agreement_gate",
            "schema_version": "1.0.0",
            "allowed": self.allowed,
            "status": self.status,
            "reasons": list(self.reasons),
            "metrics": dict(self.metrics),
            "corpus_kind": self.corpus_kind,
            "publishable_claim": self.publishable_claim,
            "claim_boundary": self.claim_boundary,
        }


def _finite_float(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    result = float(value)
    return result if math.isfinite(result) else None


def _strict_int(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def evaluate_release_agreement_gate(
    artifact: Mapping[str, object] | None,
    *,
    policy: ReleaseAgreementPolicy = _DEFAULT_POLICY,
    corpus_kind: str = "fixture",
) -> ReleaseAgreementGateResult:
    """Evaluate an adjudication-agreement report; fail closed on missing/invalid fields."""

    normalized_corpus = corpus_kind.strip().lower()
    if normalized_corpus not in {"fixture", "customer_labeled"}:
        return ReleaseAgreementGateResult(
            allowed=False,
            status="BLOCKED",
            reasons=(f"unsupported corpus_kind: {corpus_kind!r}",),
            metrics={},
            corpus_kind=normalized_corpus,
            publishable_claim=False,
        )

    if artifact is None:
        return ReleaseAgreementGateResult(
            allowed=False,
            status="BLOCKED",
            reasons=("agreement artifact missing",),
            metrics={},
            corpus_kind=normalized_corpus,
            publishable_claim=False,
        )

    reasons: list[str] = []
    if artifact.get("artifact_type") != "adjudicator_agreement":
        reasons.append(f"unexpected artifact_type: {artifact.get('artifact_type')!r}")

    source_sha = str(artifact.get("source_csv_sha256") or "").strip()
    if not _SHA256_RE.match(source_sha):
        reasons.append("source_csv_sha256 missing or not a 64-hex SHA-256 digest")

    confusion = artifact.get("confusion_matrix")
    matrix_total: int | None = None
    if not isinstance(confusion, Mapping) or len(confusion) == 0:
        reasons.append("confusion_matrix missing or empty")
    else:
        total = 0
        valid_matrix = True
        for key, value in confusion.items():
            count = _strict_int(value)
            if count is None or count < 0:
                reasons.append(f"confusion_matrix[{key!r}] must be a non-negative integer")
                valid_matrix = False
                break
            total += count
        if valid_matrix:
            if total == 0:
                reasons.append("confusion_matrix total count must be > 0")
            matrix_total = total

    adjudicator_count = _strict_int(artifact.get("adjudicator_count"))
    if adjudicator_count is None or adjudicator_count < policy.min_adjudicators:
        reasons.append(
            f"adjudicator_count {adjudicator_count!r} < required {policy.min_adjudicators}"
        )

    paired_items = _strict_int(artifact.get("paired_items"))
    if paired_items is None or paired_items < policy.min_paired_items:
        reasons.append(f"paired_items {paired_items!r} < required {policy.min_paired_items}")
    elif matrix_total is not None and matrix_total != paired_items:
        reasons.append(f"confusion_matrix sum ({matrix_total}) != paired_items ({paired_items})")

    kappa = _finite_float(artifact.get("cohens_kappa"))
    if kappa is None or kappa < policy.min_kappa or kappa > 1.0:
        reasons.append(f"cohens_kappa {kappa!r} outside [{policy.min_kappa}, 1.0]")

    alpha = _finite_float(artifact.get("krippendorff_alpha"))
    if alpha is None or alpha < policy.min_alpha or alpha > 1.0:
        reasons.append(f"krippendorff_alpha {alpha!r} outside [{policy.min_alpha}, 1.0]")

    ac1 = _finite_float(artifact.get("gwet_ac1"))
    if ac1 is None or ac1 < policy.min_ac1 or ac1 > 1.0:
        reasons.append(f"gwet_ac1 {ac1!r} outside [{policy.min_ac1}, 1.0]")

    if policy.require_customer_corpus and normalized_corpus != "customer_labeled":
        reasons.append("customer_labeled corpus required by policy")

    allowed = not reasons
    publishable = (
        allowed
        and normalized_corpus == "customer_labeled"
        and paired_items is not None
        and paired_items >= _MIN_PUBLISHABLE_PAIRED
    )
    metrics: dict[str, object] = {
        "adjudicator_count": adjudicator_count,
        "paired_items": paired_items,
        "cohens_kappa": kappa,
        "krippendorff_alpha": alpha,
        "gwet_ac1": ac1,
        "source_csv_sha256": source_sha or None,
    }
    return ReleaseAgreementGateResult(
        allowed=allowed,
        status="PASSED" if allowed else "BLOCKED",
        reasons=tuple(reasons),
        metrics=metrics,
        corpus_kind=normalized_corpus,
        publishable_claim=publishable,
    )


__all__ = [
    "ReleaseAgreementGateResult",
    "ReleaseAgreementPolicy",
    "evaluate_release_agreement_gate",
]
