"""Golden report stability on fixture baseline pack."""

from __future__ import annotations

import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from aerobim.core.config.settings import Settings
from aerobim.core.di.tokens import Tokens
from aerobim.domain.run_manifest import (
    build_run_manifest,
    capability_digest,
    compute_report_reproducibility_hash,
)
from aerobim.infrastructure.di.bootstrap import bootstrap_container
from aerobim.tools.benchmark_project_package import load_benchmark_pack, repo_root

# Pinned on project-package-baseline.json @ development profile (fixture only).
# 2026-09-03 (seventh conscious refresh): dwg_dxf / qualified_signature missing
# contour on the baseline pack. Hash is status+engine (not reason text).
# Previous pin a088dfa0…7ded430d was pre persist-reload drawing asset ids.
# 2026-09-17: analyze returns FilesystemAuditStore identity (drawing-001-page-001).
# 2026-12-03 (RTA-06): engine rows carry the element GUID and property address,
# and a missing capability is spelled out. Previous pin 259b42bb…85b9b3.
# 2026-12-23 (MARKS-01): the note WALL-01 without a wall in the model is reported
# in plain words. Same finding, new sentence. Previous pin 044d8dbd…85ba46.
# 2026-12-23 (NARR-01): 17 findings became 13, the outcome is still failed. The sentence
# about wall ГОС-002 is no longer applied to every wall, so three false errors and the false
# contradiction REI60 / REI90 are gone. A wall without a rating, a room and a mark that the
# model does not have are named as not compared. Previous pin bf19908c…a98e26.
# 2026-12-26 (deep audit): added office_ingest to capability_digest and canonical
# host-independent source_id to engine_signature. Previous pin 5d291e2e…20e4fe.
GOLDEN_BASELINE_REPRO_HASH = "93edb05d94e1e60cd133f3245412d1ca07b2bdb03575da01e2b456e819cce139"


class GoldenReportTests(unittest.TestCase):
    def test_baseline_pack_reproducibility_hash_is_stable(self) -> None:
        repo = repo_root()
        pack_path = repo / "samples" / "benchmarks" / "project-package-baseline.json"
        if not pack_path.exists():
            self.skipTest("baseline pack missing")
        pack = load_benchmark_pack(pack_path, repo_root_path=repo)

        with tempfile.TemporaryDirectory() as tmpdir:
            settings = Settings(
                application_name="golden-test",
                environment="test",
                host="127.0.0.1",
                port=8080,
                storage_dir=Path(tmpdir) / "var",
                debug=True,
            )
            settings.storage_dir.mkdir(parents=True, exist_ok=True)
            uc = bootstrap_container(settings).resolve(Tokens.ANALYZE_PROJECT_PACKAGE_USE_CASE)

            first = uc.execute(replace(pack.request, request_id="golden-a"))
            second = uc.execute(replace(pack.request, request_id="golden-b"))

        hash_first = compute_report_reproducibility_hash(first)
        hash_second = compute_report_reproducibility_hash(second)
        self.assertEqual(hash_first, hash_second)

        manifest = build_run_manifest(
            first,
            request_id="golden-a",
            pack_id=pack.pack_id,
        )
        self.assertEqual(manifest.outcome, "failed")
        self.assertFalse(manifest.passed)
        self.assertGreater(manifest.engine_finding_count, 0)
        clash_status = capability_digest(first).get("clash")
        if clash_status == "failed":
            self.skipTest(
                "GOLDEN_BASELINE_REPRO_HASH is pinned on CI without the ifcclash extra "
                "(clash=skipped). Local extra + geom-init on the tiny baseline IFC sets "
                "clash=failed and changes the digest; not a product-hash refresh."
            )
        self.assertEqual(hash_first, GOLDEN_BASELINE_REPRO_HASH)
        self.assertEqual(manifest.reproducibility_hash, GOLDEN_BASELINE_REPRO_HASH)


if __name__ == "__main__":
    unittest.main()
