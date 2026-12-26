"""Differential tests for RTA Audit 1.3 release agreement gate."""

from __future__ import annotations

import ast
import itertools
import json
import tempfile
from pathlib import Path

from aerobim.domain.release_agreement_gate import (
    ReleaseAgreementPolicy,
    evaluate_release_agreement_gate,
)
from aerobim.tools.export_release_attestation import build_attestation

_GOOD_SHA = "a" * 64


def _artifact(
    *,
    kappa: float = 0.82,
    alpha: float = 0.80,
    ac1: float = 0.85,
    paired_items: int = 60,
    adjudicator_count: int = 2,
) -> dict[str, object]:
    return {
        "artifact_type": "adjudicator_agreement",
        "source_csv_sha256": _GOOD_SHA,
        "confusion_matrix": {"TP/TP": paired_items // 2, "FP/FP": paired_items - paired_items // 2},
        "adjudicator_count": adjudicator_count,
        "paired_items": paired_items,
        "cohens_kappa": kappa,
        "krippendorff_alpha": alpha,
        "gwet_ac1": ac1,
    }


def test_missing_agreement_artifact_fails_closed() -> None:
    res = evaluate_release_agreement_gate(None)
    assert res.allowed is False
    assert res.status == "BLOCKED"
    assert res.publishable_claim is False
    assert "agreement artifact missing" in res.reasons


def test_differential_grid_over_thresholds_and_corpus() -> None:
    policy = ReleaseAgreementPolicy(
        min_kappa=0.60,
        min_alpha=0.67,
        min_ac1=0.60,
        min_paired_items=50,
        min_adjudicators=2,
        require_customer_corpus=False,
    )
    for kappa, alpha, ac1, paired, corpus in itertools.product(
        (0.59, 0.60),
        (0.66, 0.67),
        (0.59, 0.60),
        (49, 100),
        ("fixture", "customer_labeled"),
    ):
        expected_ok = kappa >= 0.60 and alpha >= 0.67 and ac1 >= 0.60 and paired >= 50
        expected_pub = expected_ok and corpus == "customer_labeled" and paired >= 100
        result = evaluate_release_agreement_gate(
            _artifact(kappa=kappa, alpha=alpha, ac1=ac1, paired_items=paired),
            policy=policy,
            corpus_kind=corpus,
        )
        assert result.allowed is expected_ok
        assert result.publishable_claim is expected_pub


def test_require_customer_corpus_and_release_attestation_hook() -> None:
    strict = ReleaseAgreementPolicy(require_customer_corpus=True)
    blocked = evaluate_release_agreement_gate(_artifact(), policy=strict, corpus_kind="fixture")
    assert blocked.allowed is False

    base_att = build_attestation()
    assert base_att["agreement_gate"] == {"status": "NOT_RUN", "allowed": None, "reasons": []}

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "agreement.json"
        path.write_text(json.dumps(_artifact()), encoding="utf-8")
        att = build_attestation(agreement_report_path=path)
        gate = att["agreement_gate"]
        assert isinstance(gate, dict)
        assert gate["status"] == "PASSED"
        assert isinstance(att["agreement_report_sha256"], str)


def test_mismatched_confusion_matrix_sum_and_upper_bounds_blocked() -> None:
    bad = _artifact(paired_items=60)
    bad["confusion_matrix"] = {"TP/TP": 10, "FP/FP": 10}
    res = evaluate_release_agreement_gate(bad)
    assert res.allowed is False
    assert any("confusion_matrix sum" in reason for reason in res.reasons)

    over = _artifact(kappa=1.2)
    res_over = evaluate_release_agreement_gate(over)
    assert res_over.allowed is False
    assert any("cohens_kappa" in reason for reason in res_over.reasons)


def test_pillow_imagemath_never_imported_in_src() -> None:
    """VEX guard for GHSA-rr9w-vmjp-9cg9 / CVE-2026-137940 (PIL.ImageMath unreachable)."""
    src_root = Path(__file__).resolve().parents[1] / "src" / "aerobim"
    offenders: list[str] = []
    for path in sorted(src_root.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "PIL.ImageMath" or alias.name.startswith("PIL.ImageMath."):
                        offenders.append(f"{path.name}:{node.lineno}")
            elif isinstance(node, ast.ImportFrom):
                if node.module == "PIL.ImageMath":
                    offenders.append(f"{path.name}:{node.lineno}")
                elif node.module == "PIL" and any(a.name == "ImageMath" for a in node.names):
                    offenders.append(f"{path.name}:{node.lineno}")
    assert offenders == [], f"PIL.ImageMath must not be imported in src/: {offenders}"
