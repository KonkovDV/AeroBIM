"""WP-R4: exported HTML places coverage map before issue sections."""

from __future__ import annotations

import unittest
from pathlib import Path

from aerobim.domain.check_coverage import coverage_from_report
from aerobim.domain.models import (
    ParsedRequirement,
    ValidationReport,
    ValidationSummary,
)
from aerobim.presentation.http.report_html import render_report_html


class ReportHtmlCoverageTests(unittest.TestCase):
    def test_coverage_section_precedes_issues(self) -> None:
        report = ValidationReport(
            report_id="r1",
            request_id="req",
            ifc_path=Path("m.ifc"),
            created_at="2026-08-08T00:00:00Z",
            requirements=(ParsedRequirement(rule_id="r", source="spec.pdf"),),
            issues=(),
            summary=ValidationSummary(
                requirement_count=1,
                issue_count=0,
                error_count=0,
                warning_count=0,
                passed=True,
            ),
        )
        data = {
            "summary": {
                "passed": True,
                "issue_count": 0,
                "error_count": 0,
                "warning_count": 0,
                "requirement_count": 1,
            },
            "issues": [
                {
                    "category": "ifc-validation",
                    "severity": "error",
                    "rule_id": "R",
                    "message": "x",
                    "priority": 10,
                }
            ],
            "coverage": coverage_from_report(report).to_dict(report=report),
        }
        html = render_report_html("r1", data)
        cov_pos = html.find("Карта покрытия проверок")
        issue_pos = html.find("IFC Model Validation")
        self.assertGreater(cov_pos, 0)
        self.assertGreater(issue_pos, cov_pos)
        self.assertIn("not_checked", html)
        self.assertIn("Пересечения инженерных систем", html)

    def test_overlay_section_only_for_allowlisted_sibling_png(self) -> None:
        data = {
            "summary": {
                "passed": False,
                "issue_count": 1,
                "error_count": 1,
                "warning_count": 0,
                "requirement_count": 0,
            },
            "issues": [],
        }
        with_img = render_report_html("r1", data, overlay_image_href="overlay-problem-zone.png")
        self.assertIn("evidence-overlay", with_img)
        self.assertIn("overlay-problem-zone.png", with_img)
        self.assertIn("Not CV", with_img)
        self.assertIn("Fixture demo", with_img)
        self.assertNotIn("evidence-claim-boundary", with_img)
        sliced = render_report_html(
            "r1",
            {
                **data,
                "kt2_release": {
                    "git_sha": "abc",
                    "package_id": "vertical-slice-2026-08-11",
                    "checkpoint_verdict": "NO_GO",
                    "verification_status": "NOT_PASS_EXPERT_REQUIRED",
                },
                "capabilities": {
                    "dwg_dxf": {
                        "status": "failed",
                        "reason": "native DWG parser is not implemented",
                    }
                },
                "drawing_annotations": [
                    {
                        "sheet_id": "A-101",
                        "source": "raster-drawing-analyzer",
                        "observed_value": "150",
                        "unit": "mm",
                        "target_ref": "WALL-01",
                        "problem_zone": {
                            "page_number": 1,
                            "x": 1.0,
                            "y": 2.0,
                            "width": 3.0,
                            "height": 4.0,
                        },
                    }
                ],
            },
            overlay_image_href="overlay-problem-zone.png",
        )
        self.assertIn("evidence-claim-boundary", sliced)
        self.assertIn("Deterministic report output", sliced)
        self.assertIn("summary.passed=false", sliced)
        self.assertIn("structural XML/ZIP only", sliced)
        self.assertIn("evidence-capabilities", sliced)
        self.assertIn("evidence-text", sliced)
        self.assertIn("run-identity", sliced)
        rejected = render_report_html("r1", data, overlay_image_href="https://evil.example/x.png")
        self.assertNotIn("evidence-overlay", rejected)
        self.assertNotIn("evil.example", rejected)
        traversal = render_report_html("r1", data, overlay_image_href="../secret.png")
        self.assertNotIn("evidence-overlay", traversal)

    def test_problem_zone_string_coordinates_do_not_crash(self) -> None:
        data = {
            "summary": {
                "passed": False,
                "issue_count": 1,
                "error_count": 1,
                "warning_count": 0,
                "requirement_count": 0,
            },
            "issues": [
                {
                    "category": "spatial",
                    "severity": "warning",
                    "rule_id": "R",
                    "message": "x",
                    "priority": 10,
                    "problem_zone": {
                        "sheet_id": "AR-01",
                        "x": "10.5",
                        "y": "20",
                    },
                }
            ],
        }
        html = render_report_html("r1", data)
        self.assertIn("AR-01", html)
        self.assertIn("(10.5, 20.0)", html)
        bad = {
            **data,
            "issues": [
                {
                    "category": "spatial",
                    "severity": "warning",
                    "rule_id": "R",
                    "message": "x",
                    "priority": 10,
                    "problem_zone": {"sheet_id": "AR-01", "x": "east", "y": "north"},
                }
            ],
        }
        skipped = render_report_html("r1", bad)
        self.assertIn("AR-01", skipped)
        self.assertNotIn("(east", skipped)
        self.assertIn("Лист: AR-01", skipped)

    def test_summary_counts_are_html_escaped(self) -> None:
        data = {
            "summary": {
                "passed": False,
                "issue_count": "<script>alert(1)</script>",
                "error_count": 0,
                "warning_count": 0,
                "requirement_count": 0,
            },
            "issues": [],
        }
        html = render_report_html("r" * 32, data)
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)
