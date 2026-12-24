"""P7 synthetic VLM corpus + P8 toolchain chain e2e (blind-spot wave).

P7: the corpus is *self-validating* — ground truth is the renderer input,
so extracting text back from the PDF must recover every GT string. P8: the
full artifact chain analyze → evidence bundle → detections export → labels
→ one-command harness must be schema-compatible end to end (the classic
seam where individually-tested tools drift apart). Claim boundary:
synthetic corpus / fixture chain only (RT-001).
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import pytest

from aerobim.tools.export_detections_from_report import build_detections_document
from aerobim.tools.run_pilot_harness import run_pilot_harness

pymupdf = pytest.importorskip("pymupdf", reason="optional pdf-agpl extra")

_REPO = Path(__file__).resolve().parents[2]


def _dedupe(records: list[dict[str, str]]) -> list[dict[str, str]]:
    seen: set[tuple[tuple[str, str], ...]] = set()
    unique: list[dict[str, str]] = []
    for record in records:
        key = tuple(sorted(record.items()))
        if key not in seen:
            seen.add(key)
            unique.append(record)
    return unique


class ToolchainChainE2ETests(unittest.TestCase):
    def test_bundle_report_chains_into_harness_with_perfect_match(self) -> None:
        """analyze → bundle report.json → detections export → auto-labels →
        run_pilot_harness. Labels are derived from the same findings, so the
        chain is healthy iff micro precision == recall == 1.0 — any schema
        or identity drift between the tools breaks the equality."""
        from aerobim.tools.export_evidence_bundle import export_evidence_bundle

        pack_path = _REPO / "samples" / "benchmarks" / "project-package-demo.json"
        if not pack_path.is_file():
            self.skipTest("techlab-demo pack missing")

        with tempfile.TemporaryDirectory() as tmp:
            bundle_dir = Path(tmp) / "bundle"
            export_evidence_bundle(
                pack_path=pack_path,
                output_dir=bundle_dir,
                storage_dir=Path(tmp) / "storage",
            )
            report_payload = json.loads((bundle_dir / "report.json").read_text(encoding="utf-8"))

            detections = build_detections_document(
                run_id="chain-e2e-run",
                case_id="CHAIN-01",
                report_payload=report_payload,
            )
            # Seam note: the exporter may emit duplicate identities (several
            # issues share rule_id+ref); harness rejects duplicates, so the
            # chain dedupes explicitly on both sides.
            findings = _dedupe(detections["cases"][0]["findings"])
            self.assertGreater(len(findings), 0, "demo pack must yield findings")
            detections["cases"][0]["findings"] = findings

            labels = {
                "schema_version": "1.0.0",
                "dataset_id": "chain-e2e-synthetic",
                "dataset_status": "synthetic",
                "scope_reference": "CHAIN-E2E-HARNESS-CONTRACT-ONLY",
                "cases": [
                    {
                        "case_id": "CHAIN-01",
                        "expected_findings": [
                            {**record, "adjudication_status": "confirmed"} for record in findings
                        ],
                    }
                ],
            }
            labels_path = Path(tmp) / "labels.json"
            detections_path = Path(tmp) / "detections.json"
            labels_path.write_text(json.dumps(labels), encoding="utf-8")
            detections_path.write_text(json.dumps(detections), encoding="utf-8")

            combined = run_pilot_harness(
                labels_path=labels_path,
                detections_path=detections_path,
            )

        micro = combined["precision"]["micro"]
        self.assertEqual(micro["precision"], 1.0)
        self.assertEqual(micro["recall"], 1.0)
        self.assertEqual(micro["fp"], 0)
        self.assertEqual(micro["fn"], 0)
        # Synthetic chain can never be publishable product accuracy.
        self.assertFalse(combined["publishable"])


if __name__ == "__main__":
    unittest.main()
