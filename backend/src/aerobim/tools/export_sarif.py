"""CLI: export a stored ValidationReport as OASIS SARIF 2.1.0 JSON."""

from __future__ import annotations

import argparse
from pathlib import Path

from aerobim.core.di.tokens import Tokens
from aerobim.domain.run_manifest import build_run_manifest
from aerobim.domain.sarif_export import render_sarif_json
from aerobim.tools._cli_base import container_from_env, run_cli


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report-id", required=True, help="Stored report id")
    parser.add_argument("--storage-dir", type=Path, default=None, help="Storage directory override")
    parser.add_argument("--locale", choices=("ru", "en"), default="ru", help="Export locale")
    parser.add_argument(
        "--exclude-advisory",
        action="store_true",
        help="Omit advisory notes from SARIF output",
    )
    parser.add_argument("--out", type=Path, default=None, help="Write SARIF JSON to this path")
    args = parser.parse_args(argv)

    def _run() -> int:
        container = container_from_env(storage_dir=args.storage_dir)
        report_store = container.resolve(Tokens.AUDIT_REPORT_STORE)
        report = report_store.get(args.report_id)
        if report is None:
            raise FileNotFoundError(f"report not found: {args.report_id}")
        review_events = ()
        if container.is_registered(Tokens.REVIEW_EVENT_STORE):
            review_store = container.resolve(Tokens.REVIEW_EVENT_STORE)
            review_events = tuple(review_store.list_for_report(args.report_id))
        manifest = build_run_manifest(report, request_id=report.request_id)
        sarif_text = render_sarif_json(
            report,
            review_events=review_events,
            locale=args.locale,
            include_advisory=not args.exclude_advisory,
            reproducibility_hash=manifest.reproducibility_hash,
        )
        if args.out is not None:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(sarif_text, encoding="utf-8", newline="\n")
        else:
            print(sarif_text, end="")
        return 0

    return run_cli(_run)


if __name__ == "__main__":
    raise SystemExit(main())
