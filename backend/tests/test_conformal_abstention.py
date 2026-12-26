"""Tests for conformal abstention, SCoRE e-values, and shift audit metrics."""

from __future__ import annotations

import math

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from aerobim.domain.conformal_abstention import (
    ConformalExample,
    conformal_p_value,
    evaluate_conformal_abstention,
    score_conformal_evalue,
    split_conformal_quantile,
)


def test_split_conformal_quantile_is_conservative_for_small_n() -> None:
    assert split_conformal_quantile([0.1, 0.2, 0.3], alpha=0.10) == 1.0
    q = split_conformal_quantile([0.05 * i for i in range(1, 20)], alpha=0.10)
    assert math.isclose(q, 0.90)


def test_conformal_abstention_reports_empty_set_rate_and_publishable_lock() -> None:
    cal = [
        ConformalExample(f"c-{i}", {"ok": 0.90, "fail": 0.10}, true_label="ok") for i in range(20)
    ]
    # Include singleton, ambiguous, and empty (OOD shift) examples.
    ev = [
        ConformalExample("e-singleton", {"ok": 0.95, "fail": 0.05}, true_label="ok"),
        ConformalExample("e-ambig", {"ok": 0.92, "fail": 0.91}, true_label="fail"),
        ConformalExample("e-empty", {"ok": 0.20, "fail": 0.15}, true_label="ok"),
    ]
    report = evaluate_conformal_abstention(cal, ev, alpha=0.10, corpus_kind="fixture")
    assert report.publishable is False
    assert report.writes_summary_passed is False
    assert report.empty_set_rate == pytest.approx(1.0 / 3.0)
    assert report.ambiguous_set_rate == pytest.approx(1.0 / 3.0)
    assert report.singleton_rate == pytest.approx(1.0 / 3.0)
    assert report.abstention_rate == pytest.approx(2.0 / 3.0)
    assert report.baseline_abstention_rate == pytest.approx(2.0 / 3.0)
    assert report.empirical_coverage is not None
    assert report.delta_selective_error is not None

    unlabeled = [ConformalExample("u-1", {"ok": 0.9, "fail": 0.1})]
    unlabeled_report = evaluate_conformal_abstention(
        cal, unlabeled, alpha=0.10, corpus_kind="customer_labeled"
    )
    assert unlabeled_report.all_eval_labeled is False
    assert unlabeled_report.empirical_coverage is None
    assert unlabeled_report.selective_error_rate is None
    assert unlabeled_report.publishable is False


def test_conformal_publishable_only_for_large_labeled_customer_corpus() -> None:
    cal = [
        ConformalExample(f"c-{i}", {"ok": 0.9, "fail": 0.1}, true_label="ok") for i in range(100)
    ]
    ev = [ConformalExample(f"e-{i}", {"ok": 0.9, "fail": 0.1}, true_label="ok") for i in range(100)]
    assert evaluate_conformal_abstention(cal, ev, corpus_kind="fixture").publishable is False
    assert (
        evaluate_conformal_abstention(cal, ev, corpus_kind="customer_labeled").publishable is True
    )


def test_conformal_p_value_and_score_evalue_bounds() -> None:
    cal = [0.1, 0.2, 0.3, 0.4]
    p = conformal_p_value(cal, 0.25)
    assert 0.0 < p <= 1.0
    e_val = score_conformal_evalue(cal, 0.25)
    assert e_val > 0.0


@settings(max_examples=50, deadline=None)
@given(
    scores=st.lists(
        st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False),
        min_size=1,
        max_size=40,
    ),
    alpha_low=st.floats(min_value=0.05, max_value=0.45, allow_nan=False, allow_infinity=False),
    alpha_high=st.floats(min_value=0.50, max_value=0.95, allow_nan=False, allow_infinity=False),
)
def test_quantile_is_monotone_in_alpha(
    scores: list[float], alpha_low: float, alpha_high: float
) -> None:
    assert split_conformal_quantile(scores, alpha_low) >= split_conformal_quantile(
        scores, alpha_high
    )


def test_rejects_non_finite_scores() -> None:
    with pytest.raises(ValueError, match="finite"):
        split_conformal_quantile([float("nan")], alpha=0.1)
    with pytest.raises(ValueError, match="alpha"):
        split_conformal_quantile([0.1], alpha=1.0)
