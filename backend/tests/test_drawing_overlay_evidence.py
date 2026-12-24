"""Marks on a sheet picture are drawn where the finding points."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from aerobim.tools.render_drawing_overlay_evidence import render_overlay

_REPO = Path(__file__).resolve().parents[2]


class DrawingOverlayEvidenceTests(unittest.TestCase):
    def test_renders_png_with_zone(self) -> None:
        pdf = _REPO / "samples" / "demo" / "vertical-slice-2026-08-11" / "a101-wall-thickness.pdf"
        if not pdf.is_file():
            self.skipTest("vertical-slice PDF missing")
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "overlay.png"
            meta = render_overlay(
                pdf_path=pdf,
                out_png=out,
                zone={"x": 72.0, "y": 62.0, "width": 150.0, "height": 14.0},
            )
            self.assertTrue(out.is_file())
            self.assertEqual(len(str(meta["sha256"])), 64)
            self.assertEqual(meta["renderer"], "pypdfium2")
            self.assertIn("not CV", str(meta["claim_boundary"]))


if __name__ == "__main__":
    unittest.main()
