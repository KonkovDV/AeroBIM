"""Split conformal abstention and shift-audit metrics (SCoRE-style e-values).

Builds finite-sample conformal prediction sets from held-out calibration scores
and turns candidate nonconformity scores into anytime-valid e-values via the
Vovk-Wang mixture calibrator (``domain.sequential_inference``). Follows the
2026 shift-audit guidance (arXiv:2603.24704, arXiv:2611.01512): always report
the empty-set rate (out-of-distribution / shift signal) alongside abstention
rate and a matched-abstention novelty/max-confidence baseline.

Claim boundary: finite-sample coverage requires exchangeability between
calibration and evaluation. Outside a labeled real-project corpus with at least
100 calibration and 100 evaluation items, ``publishable`` stays ``False``.
Advisory analytics only (ADR-001): never writes ``summary.passed``.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from aerobim.domain.sequential_inference import calibrate_p_to_e_mixture

_MIN_PUBLISHABLE_N = 100
_CLAIM_BOUNDARY = (
    "conformal abstention quantifies split-calibration uncertainty under exchangeability; "
    "publishable requires corpus_kind=customer_labeled with n_cal>=100 and n_eval>=100"
)

DecisionKind = Literal["accept", "abstain_ambiguous", "abstain_empty"]
CorpusKind = Literal["fixture", "customer_labeled"]


@dataclass(frozen=True)
class ConformalExample:
    """One scored example for split conformal calibration or evaluation."""

    example_id: str
    class_scores: Mapping[str, float]
    true_label: str | None = None
    novelty_score: float | None = None


@dataclass(frozen=True)
class ConformalPredictionDecision:
    """Conformal prediction set and abstention decision for one example."""

    example_id: str
    prediction_set: tuple[str, ...]
    decision: DecisionKind
    hitl_required: bool
    top_label: str | None
    top_score: float
    novelty_score: float
    score_evalue: float
    covered: bool | None

    def to_dict(self) -> dict[str, object]:
        return {
            "example_id": self.example_id,
            "prediction_set": list(self.prediction_set),
            "decision": self.decision,
            "hitl_required": self.hitl_required,
            "top_label": self.top_label,
            "top_score": round(self.top_score, 6),
            "novelty_score": round(self.novelty_score, 6),
            "score_evalue": round(self.score_evalue, 6),
            "covered": self.covered,
        }


@dataclass(frozen=True)
class ShiftAuditReport:
    """Summary of conformal abstention, empty-set shift rate, and baseline delta."""

    alpha: float
    q_hat: float
    n_calibration: int
    n_evaluation: int
    corpus_kind: CorpusKind
    all_eval_labeled: bool
    publishable: bool
    singleton_rate: float
    abstention_rate: float
    ambiguous_set_rate: float
    empty_set_rate: float
    mean_set_size: float
    mean_score_evalue: float
    empirical_coverage: float | None
    selective_error_rate: float | None
    baseline_abstention_rate: float
    baseline_selective_error_rate: float | None
    delta_selective_error: float | None
    decisions: tuple[ConformalPredictionDecision, ...]
    writes_summary_passed: bool = False
    claim_boundary: str = _CLAIM_BOUNDARY

    def to_dict(self) -> dict[str, object]:
        return {
            "artifact_type": "conformal_abstention_shift_audit",
            "schema_version": "1.0.0",
            "alpha": self.alpha,
            "q_hat": round(self.q_hat, 6),
            "n_calibration": self.n_calibration,
            "n_evaluation": self.n_evaluation,
            "corpus_kind": self.corpus_kind,
            "all_eval_labeled": self.all_eval_labeled,
            "publishable": self.publishable,
            "singleton_rate": round(self.singleton_rate, 6),
            "abstention_rate": round(self.abstention_rate, 6),
            "ambiguous_set_rate": round(self.ambiguous_set_rate, 6),
            "empty_set_rate": round(self.empty_set_rate, 6),
            "mean_set_size": round(self.mean_set_size, 6),
            "mean_score_evalue": round(self.mean_score_evalue, 6),
            "empirical_coverage": (
                None if self.empirical_coverage is None else round(self.empirical_coverage, 6)
            ),
            "selective_error_rate": (
                None if self.selective_error_rate is None else round(self.selective_error_rate, 6)
            ),
            "baseline_abstention_rate": round(self.baseline_abstention_rate, 6),
            "baseline_selective_error_rate": (
                None
                if self.baseline_selective_error_rate is None
                else round(self.baseline_selective_error_rate, 6)
            ),
            "delta_selective_error": (
                None if self.delta_selective_error is None else round(self.delta_selective_error, 6)
            ),
            "decisions": [item.to_dict() for item in self.decisions],
            "writes_summary_passed": self.writes_summary_passed,
            "claim_boundary": self.claim_boundary,
        }


def _validate_unit_score(value: float, *, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a real number in [0, 1]")
    score = float(value)
    if not math.isfinite(score) or score < 0.0 or score > 1.0:
        raise ValueError(f"{label} must be finite and in [0, 1], got {value!r}")
    return score


def _validate_class_scores(example: ConformalExample) -> dict[str, float]:
    if not example.class_scores:
        raise ValueError(f"example {example.example_id!r} has empty class_scores")
    cleaned: dict[str, float] = {}
    for class_name, raw_score in example.class_scores.items():
        cleaned[str(class_name)] = _validate_unit_score(
            raw_score, label=f"class_scores[{example.example_id!r}][{class_name!r}]"
        )
    return cleaned


def split_conformal_quantile(calibration_scores: Sequence[float], alpha: float) -> float:
    """Exact finite-sample split-conformal quantile at miscoverage level ``alpha``.

    Index ``k = ceil((n + 1) * (1 - alpha))``. When ``k > n``, returns ``1.0``
    so prediction sets stay conservatively valid (fail-closed).
    """

    if isinstance(alpha, bool) or not math.isfinite(alpha) or not (0.0 < alpha < 1.0):
        raise ValueError(f"alpha must lie strictly inside (0, 1), got {alpha!r}")
    if not calibration_scores:
        raise ValueError("calibration_scores must be non-empty")
    validated = sorted(
        _validate_unit_score(score, label="calibration_score") for score in calibration_scores
    )
    from decimal import ROUND_CEILING, Decimal

    n = len(validated)
    rank_dec = (Decimal(n + 1) * (Decimal("1") - Decimal(str(alpha)))).to_integral_value(
        rounding=ROUND_CEILING
    )
    rank = int(rank_dec)
    if rank > n:
        return 1.0
    if rank <= 1:
        return validated[0]
    return validated[rank - 1]


def conformal_p_value(calibration_scores: Sequence[float], candidate_score: float) -> float:
    """Smoothed conformal p-value ``(1 + #{s_i >= s}) / (n + 1)``."""

    if not calibration_scores:
        raise ValueError("calibration_scores must be non-empty")
    cand = _validate_unit_score(candidate_score, label="candidate_score")
    validated = [
        _validate_unit_score(score, label="calibration_score") for score in calibration_scores
    ]
    greater_or_equal = sum(1 for score in validated if score >= cand)
    return (1.0 + greater_or_equal) / (len(validated) + 1.0)


def score_conformal_evalue(calibration_scores: Sequence[float], candidate_score: float) -> float:
    """SCoRE-style anytime-valid e-value calibrated from the conformal p-value."""

    return calibrate_p_to_e_mixture(conformal_p_value(calibration_scores, candidate_score))


def _example_novelty(example: ConformalExample, top_score: float) -> float:
    if example.novelty_score is not None:
        return _validate_unit_score(example.novelty_score, label="novelty_score")
    return 1.0 - top_score


def evaluate_conformal_abstention(
    calibration: Sequence[ConformalExample],
    evaluation: Sequence[ConformalExample],
    *,
    alpha: float = 0.10,
    corpus_kind: CorpusKind = "fixture",
) -> ShiftAuditReport:
    """Run split conformal abstention and compare against a matched novelty baseline."""

    if corpus_kind not in ("fixture", "customer_labeled"):
        raise ValueError(f"unsupported corpus_kind: {corpus_kind!r}")
    if not calibration:
        raise ValueError("calibration set must be non-empty")
    if not evaluation:
        raise ValueError("evaluation set must be non-empty")

    cal_scores: list[float] = []
    for example in calibration:
        scores = _validate_class_scores(example)
        if example.true_label is None or example.true_label not in scores:
            raise ValueError(
                f"calibration example {example.example_id!r} must carry true_label in class_scores"
            )
        cal_scores.append(1.0 - scores[example.true_label])

    q_hat = split_conformal_quantile(cal_scores, alpha)
    decisions: list[ConformalPredictionDecision] = []
    all_eval_labeled = True

    eval_meta: list[tuple[ConformalExample, str, float, float, bool | None]] = []
    for example in evaluation:
        scores = _validate_class_scores(example)
        top_label, top_score = max(scores.items(), key=lambda pair: (pair[1], pair[0]))
        novelty = _example_novelty(example, top_score)
        pred_set = tuple(sorted(label for label, prob in scores.items() if (1.0 - prob) <= q_hat))
        if len(pred_set) == 1:
            decision: DecisionKind = "accept"
            hitl_required = False
        elif len(pred_set) == 0:
            decision = "abstain_empty"
            hitl_required = True
        else:
            decision = "abstain_ambiguous"
            hitl_required = True

        covered: bool | None
        if example.true_label is None:
            all_eval_labeled = False
            covered = None
        else:
            covered = example.true_label in pred_set

        e_val = score_conformal_evalue(cal_scores, 1.0 - top_score)
        decisions.append(
            ConformalPredictionDecision(
                example_id=example.example_id,
                prediction_set=pred_set,
                decision=decision,
                hitl_required=hitl_required,
                top_label=top_label,
                top_score=top_score,
                novelty_score=novelty,
                score_evalue=e_val,
                covered=covered,
            )
        )
        eval_meta.append((example, top_label, top_score, novelty, covered))

    n_eval = len(decisions)
    n_singleton = sum(1 for item in decisions if item.decision == "accept")
    n_ambiguous = sum(1 for item in decisions if item.decision == "abstain_ambiguous")
    n_empty = sum(1 for item in decisions if item.decision == "abstain_empty")
    n_abstain = n_ambiguous + n_empty

    singleton_rate = n_singleton / n_eval
    abstention_rate = n_abstain / n_eval
    ambiguous_set_rate = n_ambiguous / n_eval
    empty_set_rate = n_empty / n_eval
    mean_set_size = sum(len(item.prediction_set) for item in decisions) / n_eval
    mean_score_evalue = sum(item.score_evalue for item in decisions) / n_eval

    # Matched-abstention novelty/max-confidence baseline: reject the same count
    # of highest-novelty evaluation items (ties broken deterministically by id).
    ranked_indices = sorted(
        range(n_eval),
        key=lambda idx: (-eval_meta[idx][3], eval_meta[idx][0].example_id),
    )
    baseline_abstained = set(ranked_indices[:n_abstain])
    baseline_abstention_rate = len(baseline_abstained) / n_eval

    empirical_coverage: float | None = None
    selective_error_rate: float | None = None
    baseline_selective_error_rate: float | None = None
    delta_selective_error: float | None = None
    if all_eval_labeled:
        covered_count = sum(1 for item in decisions if item.covered is True)
        empirical_coverage = covered_count / n_eval
        accepted = [(idx, item) for idx, item in enumerate(decisions) if item.decision == "accept"]
        if accepted:
            conformal_errors = sum(
                1 for idx, item in accepted if item.top_label != eval_meta[idx][0].true_label
            )
            selective_error_rate = conformal_errors / len(accepted)
        else:
            selective_error_rate = None

        base_accepted = [idx for idx in range(n_eval) if idx not in baseline_abstained]
        if base_accepted:
            base_errors = sum(
                1 for idx in base_accepted if eval_meta[idx][1] != eval_meta[idx][0].true_label
            )
            baseline_selective_error_rate = base_errors / len(base_accepted)
        else:
            baseline_selective_error_rate = None
        delta_selective_error = (
            None
            if selective_error_rate is None or baseline_selective_error_rate is None
            else selective_error_rate - baseline_selective_error_rate
        )

    publishable = (
        corpus_kind == "customer_labeled"
        and len(calibration) >= _MIN_PUBLISHABLE_N
        and n_eval >= _MIN_PUBLISHABLE_N
        and all_eval_labeled
    )

    return ShiftAuditReport(
        alpha=alpha,
        q_hat=q_hat,
        n_calibration=len(calibration),
        n_evaluation=n_eval,
        corpus_kind=corpus_kind,
        all_eval_labeled=all_eval_labeled,
        publishable=publishable,
        singleton_rate=singleton_rate,
        abstention_rate=abstention_rate,
        ambiguous_set_rate=ambiguous_set_rate,
        empty_set_rate=empty_set_rate,
        mean_set_size=mean_set_size,
        mean_score_evalue=mean_score_evalue,
        empirical_coverage=empirical_coverage,
        selective_error_rate=selective_error_rate,
        baseline_abstention_rate=baseline_abstention_rate,
        baseline_selective_error_rate=baseline_selective_error_rate,
        delta_selective_error=delta_selective_error,
        decisions=tuple(decisions),
        writes_summary_passed=False,
        claim_boundary=_CLAIM_BOUNDARY,
    )


__all__ = [
    "ConformalExample",
    "ConformalPredictionDecision",
    "CorpusKind",
    "DecisionKind",
    "ShiftAuditReport",
    "conformal_p_value",
    "evaluate_conformal_abstention",
    "score_conformal_evalue",
    "split_conformal_quantile",
]
