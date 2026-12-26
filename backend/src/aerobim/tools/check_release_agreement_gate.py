"""CLI: fail-closed release agreement gate (RTA Audit 1.3)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from aerobim.domain.release_agreement_gate import (
    ReleaseAgreementPolicy,
    evaluate_release_agreement_gate,
)
from aerobim.tools.measure_adjudicator_agreement import measure_adjudication_csv


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--agreement-json", type=Path, help="Existing adjudicator_agreement JSON")
    source.add_argument("--csv", type=Path, help="Multi-rater adjudication CSV")
    parser.add_argument(
        "--corpus-kind",
        choices=("fixture", "customer_labeled"),
        default="fixture",
        help="Corpus classification for publishable claim check",
    )
    parser.add_argument(
        "--require-customer-corpus",
        action="store_true",
        help="Fail closed unless corpus-kind is customer_labeled",
    )
    parser.add_argument("--min-kappa", type=float, default=0.60)
    parser.add_argument("--min-alpha", type=float, default=0.67)
    parser.add_argument("--min-ac1", type=float, default=0.60)
    parser.add_argument("--min-paired-items", type=int, default=50)
    args = parser.parse_args(argv)

    policy = ReleaseAgreementPolicy(
        min_kappa=args.min_kappa,
        min_alpha=args.min_alpha,
        min_ac1=args.min_ac1,
        min_paired_items=args.min_paired_items,
        require_customer_corpus=args.require_customer_corpus,
    )
    artifact: dict[str, object] | None
    if args.csv is not None:
        artifact = measure_adjudication_csv(args.csv)
    else:
        try:
            raw = json.loads(args.agreement_json.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(
                json.dumps(
                    {
                        "allowed": False,
                        "status": "BLOCKED",
                        "reasons": [f"agreement JSON unreadable: {exc}"],
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 1
        artifact = raw if isinstance(raw, dict) else None

    result = evaluate_release_agreement_gate(
        artifact,
        policy=policy,
        corpus_kind=args.corpus_kind,
    )
    print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    return 0 if result.allowed else 1


if __name__ == "__main__":
    raise SystemExit(main())
