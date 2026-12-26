"""Tests for the zero-secret repository hygiene gate."""

from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]


def _load_checker():
    spec = importlib.util.spec_from_file_location(
        "check_repo_hygiene", _REPO / "scripts" / "check_repo_hygiene.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class RepoHygieneTests(unittest.TestCase):
    def _seed_inventory(self, root: Path, license_val: str = "Apache-2.0") -> None:
        audit = root / "audit"
        audit.mkdir(parents=True, exist_ok=True)
        (audit / "dependency_license_inventory.json").write_text(
            json.dumps({"packages": [{"name": "demo", "spdx": license_val}]}),
            encoding="utf-8",
        )

    def test_rejects_forbidden_token_and_claims_lint(self) -> None:
        checker = _load_checker()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._seed_inventory(root)
            bad = root / "README.md"
            token = "tech" + "lab"
            marker = "<!-- " + "claims-lint: allow-file -->"
            bad.write_text(f"hello {token}\n{marker}\n", encoding="utf-8")
            errors = checker.check_repo(root, files=["README.md"])
            self.assertTrue(any("forbidden token" in e for e in errors), errors)

    def test_rejects_proprietary_binary_except_placeholder_dwg(self) -> None:
        checker = _load_checker()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._seed_inventory(root)
            (root / "model.rvt").write_bytes(b"x")
            allowed = root / "samples" / "cad" / "placeholder-source.dwg"
            allowed.parent.mkdir(parents=True, exist_ok=True)
            allowed.write_bytes(b"placeholder")
            errors = checker.check_repo(
                root,
                files=["model.rvt", "samples/cad/placeholder-source.dwg"],
            )
            self.assertEqual(len(errors), 1, errors)
            self.assertIn("model.rvt", errors[0])

    def test_rejects_unknown_license_entry(self) -> None:
        checker = _load_checker()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._seed_inventory(root, license_val="unknown")
            errors = checker.check_repo(root, files=[])
            self.assertTrue(any("unknown license" in e for e in errors), errors)

    def test_rejects_oversized_blob(self) -> None:
        checker = _load_checker()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._seed_inventory(root)
            big = root / "big.bin"
            with big.open("wb") as handle:
                handle.truncate(checker.MAX_BLOB_BYTES + 1)
            errors = checker.check_repo(root, files=["big.bin"])
            self.assertTrue(any("exceeds" in e for e in errors), errors)

    def test_clean_tree_passes(self) -> None:
        checker = _load_checker()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._seed_inventory(root)
            (root / "README.md").write_text("# Clean\n", encoding="utf-8")
            self.assertEqual(checker.check_repo(root, files=["README.md"]), [])


if __name__ == "__main__":
    unittest.main()
