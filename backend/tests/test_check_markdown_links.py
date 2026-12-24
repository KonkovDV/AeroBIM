"""Relative markdown links in jury trees resolve; K3 ticksheet stays in quality/."""

from __future__ import annotations

import unittest
from pathlib import Path

from aerobim.tools.check_markdown_links import check_links

_REPO = Path(__file__).resolve().parents[2]
_DOCUMENTS = ("docs/", "presentation/", ".github/", "README")


class CheckMarkdownLinksTests(unittest.TestCase):
    def test_documents_have_no_broken_relative_links(self) -> None:
        errors = [
            item
            for item in check_links(_REPO)
            if any(prefix in item.replace("\\", "/") for prefix in _DOCUMENTS)
        ]
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
