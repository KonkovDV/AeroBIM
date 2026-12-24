"""Inventory guard for pilot threat-model / security control surfaces."""

from __future__ import annotations

import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


class PilotThreatModelInventoryTests(unittest.TestCase):
    def test_threat_model_and_key_security_modules_exist(self) -> None:
        threat_model = REPO_ROOT / "docs" / "security.md"
        self.assertTrue(threat_model.is_file(), threat_model)
        text = threat_model.read_text(encoding="utf-8")
        self.assertIn("POST-05", text)
        self.assertIn("NOT_IMPLEMENTED", text)
        self.assertIn("Единый вход готовым не считается", text)
        self.assertNotIn("SSO is production-ready", text)

        required = [
            REPO_ROOT / "backend" / "tests" / "test_api_security.py",
            REPO_ROOT / "backend" / "tests" / "test_rt_phase4_security.py",
            REPO_ROOT / "backend" / "tests" / "test_upload_content_security.py",
            REPO_ROOT / "backend" / "tests" / "test_rt_remediation_post.py",
            REPO_ROOT / "backend" / "tests" / "test_storage_tokens_review_and_quota.py",
            REPO_ROOT / "backend" / "tests" / "test_http_headers_and_file_limits.py",
            REPO_ROOT / "docs" / "security.md",
            REPO_ROOT / ".github" / "SECURITY.md",
        ]
        for path in required:
            self.assertTrue(path.is_file(), path)


if __name__ == "__main__":
    unittest.main()
