"""Honesty lock: capabilities, OIDC PKCE stub, README independence, and repo hygiene."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from aerobim.core.config.settings import Settings
from aerobim.core.di.tokens import Tokens
from aerobim.domain.architecture import PrecisionClaim, precision_claim_publishable_with_agreement
from aerobim.domain.cad_ingest import NATIVE_DWG_ODA_ENABLED_NO_SDK_REASON
from aerobim.domain.checkpoint import SPEECH_FORMULA_EN, SPEECH_FORMULA_RU
from aerobim.domain.system_capabilities import (
    build_auth_bff_capability,
    build_system_capabilities_payload,
)
from aerobim.infrastructure.adapters.ezdxf_cad_model_ingestor import EzdxfCadModelIngestor
from aerobim.infrastructure.adapters.oda_cad_model_ingestor import OdaCadModelIngestor
from aerobim.infrastructure.auth.oidc_bff_stubs import (
    InMemoryOidcBffStateStore,
    build_idp_authorize_url_draft,
    build_login_stub_payload,
)
from aerobim.infrastructure.di.bootstrap import bootstrap_container


def _git_ls_files(*args: str) -> str:
    git = shutil.which("git")
    if not git:
        raise unittest.SkipTest("git executable not found")
    return subprocess.check_output(
        [git, "ls-files", *args],
        cwd=Path(__file__).resolve().parents[2],
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def _tracked_channel_brand_hits() -> list[str]:
    """Public tree must not name third-party private pilot parties."""
    git = shutil.which("git")
    if not git:
        raise unittest.SkipTest("git executable not found")
    repo = Path(__file__).resolve().parents[2]
    latin = "samo" + "let"
    cyr_e = "\u0441\u0430\u043c\u043e\u043b\u0435\u0442"
    cyr_yo = "\u0441\u0430\u043c\u043e\u043b\u0451\u0442"
    typ_tok = "SAM" + "-TYP"
    ar_tok = "SAM" + "-AR"
    proc = subprocess.run(
        [
            git,
            "grep",
            "-I",
            "-n",
            "-i",
            "-E",
            "-e",
            latin,
            "-e",
            cyr_e,
            "-e",
            cyr_yo,
            "-e",
            typ_tok,
            "-e",
            ar_tok,
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    hits: list[str] = []
    allow_prefix = "samples/xsd/minstroy/"
    for line in (proc.stdout or "").splitlines():
        rel = line.split(":", 1)[0].replace("\\", "/")
        if rel.startswith(allow_prefix):
            continue
        hits.append(line)
    listed = _git_ls_files()
    for rel in listed.splitlines():
        norm = rel.strip().replace("\\", "/")
        if not norm or norm.startswith(allow_prefix):
            continue
        if latin in norm.lower():
            hits.append(norm)
    return hits


class CustomerBlockerHonestyLockTests(unittest.TestCase):
    def test_auth_bff_stays_not_implemented_with_pkce_field(self) -> None:
        payload = build_auth_bff_capability()
        self.assertEqual(payload["status"], "NOT_IMPLEMENTED")
        self.assertIn("phase_2_5_pkce", payload)
        hitl = payload["hitl_write"]
        self.assertIsInstance(hitl, dict)
        self.assertFalse(hitl["ui_role_is_acl"])

    def test_system_capabilities_forbid_mep_ok_and_native_dwg(self) -> None:
        caps = build_system_capabilities_payload()
        directions = caps["direction_contracts"]
        assert isinstance(directions, list)
        mep = next(c for c in directions if c["capability"] == "mep_system_graph")
        dwg = next(c for c in directions if c["capability"] == "native_dwg")
        self.assertNotEqual(mep["status"], "ok")
        self.assertEqual(dwg["status"], "missing")
        honesty = caps["honesty"]
        assert isinstance(honesty, dict)
        mep_clash = honesty["mep_system_clash"]
        assert isinstance(mep_clash, dict)
        self.assertNotEqual(mep_clash.get("status"), "ok")
        auth = caps["auth_bff"]
        assert isinstance(auth, dict)
        self.assertEqual(auth["status"], "NOT_IMPLEMENTED")

    def test_fixture_precision_not_publishable(self) -> None:
        claim = PrecisionClaim(
            metric="macro_precision",
            value=0.99,
            corpus_id="fixture-1",
            corpus_kind="fixture",
            adjudicators=2,
            date="2026-08-11",
            held_out_split=True,
            fn_tracked=True,
        )
        self.assertFalse(claim.publishable)
        self.assertFalse(
            precision_claim_publishable_with_agreement(
                claim,
                agreement={
                    "pass_threshold_0_60": True,
                    "pass_alpha_0_67": True,
                    "krippendorff_alpha": 0.9,
                },
            )
        )

    def test_analyze_cad_ingestor_is_ezdxf_not_oda(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings = Settings(
                application_name="rt-lock",
                environment="test",
                host="127.0.0.1",
                port=8080,
                storage_dir=Path(tmp) / "var",
                debug=True,
                oda_cad_enabled=True,
            )
            settings.storage_dir.mkdir(parents=True, exist_ok=True)
            container = bootstrap_container(settings)
            cad = container.resolve(Tokens.CAD_MODEL_INGESTOR)
            oda = container.resolve(Tokens.ODA_CAD_MODEL_INGESTOR)
            self.assertIsInstance(cad, EzdxfCadModelIngestor)
            self.assertIsInstance(oda, OdaCadModelIngestor)
            self.assertIsNot(type(cad), type(oda))
            result = OdaCadModelIngestor(enabled=True).ingest(Path(tmp) / "x.dwg")
            self.assertFalse(result.supported)
            self.assertEqual(result.reason, NATIVE_DWG_ODA_ENABLED_NO_SDK_REASON)


class OidcBffPhase25PkceTests(unittest.TestCase):
    def test_login_issues_pkce_without_exposing_verifier(self) -> None:
        store = InMemoryOidcBffStateStore()
        entry = store.issue(redirect_uri="https://app.example/cb")
        self.assertTrue(entry.code_verifier)
        self.assertTrue(entry.code_challenge)
        login = build_login_stub_payload(state_entry=entry)
        self.assertEqual(login["pkce"]["code_challenge_method"], "S256")
        self.assertEqual(login["pkce"]["code_challenge"], entry.code_challenge)
        self.assertNotIn("code_verifier", login)
        self.assertNotIn("code_verifier", login.get("pkce", {}))
        self.assertIsNone(login["idp_redirect_url"])
        self.assertEqual(login["status"], "NOT_IMPLEMENTED")

    def test_lab_env_builds_authorize_url_draft(self) -> None:
        store = InMemoryOidcBffStateStore()
        entry = store.issue(redirect_uri="https://app.example/cb")
        assert entry.code_challenge is not None
        blocked = build_login_stub_payload(
            state_entry=entry,
            authorize_endpoint="https://idp.example/oauth/authorize",
            client_id="aerobim-lab",
        )
        self.assertIsNone(blocked["idp_redirect_url"])
        self.assertFalse(blocked["redirect_uri_allowlisted"])
        login = build_login_stub_payload(
            state_entry=entry,
            authorize_endpoint="https://idp.example/oauth/authorize",
            client_id="aerobim-lab",
            redirect_uri_allowlist=("https://app.example/cb",),
        )
        url = login["idp_redirect_url"]
        self.assertIsInstance(url, str)
        self.assertIn("code_challenge=", url)
        self.assertIn("code_challenge_method=S256", url)
        self.assertIn("nonce=", url)
        self.assertIn("client_id=aerobim-lab", url)
        self.assertEqual(login["status"], "NOT_IMPLEMENTED")
        self.assertTrue(login["redirect_uri_allowlisted"])
        draft = build_idp_authorize_url_draft(
            authorize_endpoint="https://idp.example/oauth/authorize",
            client_id="aerobim-lab",
            redirect_uri="https://app.example/cb",
            state=entry.state,
            code_challenge=entry.code_challenge,
            nonce=entry.nonce,
        )
        self.assertEqual(url, draft)


class StandaloneSurfaceHonestyTests(unittest.TestCase):
    def _repo(self) -> Path:
        return Path(__file__).resolve().parents[2]

    def _is_tracked(self, rel: str) -> bool:
        return bool(_git_ls_files("--", rel).strip())

    def test_readme_is_standalone_not_a_programme_pitch(self) -> None:
        repo = self._repo()
        for name in ("README.md", "README.ru.md"):
            text = (repo / name).read_text(encoding="utf-8")
            for marker in (
                "Техлаб",
                "TechLab",
                "комиссия № 7",
                "commission № 7",
                "Для жюри",
                "For the jury",
                "customer_go",
                "## Checkpoint",
                SPEECH_FORMULA_RU,
                SPEECH_FORMULA_EN,
            ):
                self.assertNotIn(marker, text, msg=f"{name}: {marker[:40]}")
            self.assertIn("NOT_VERIFIED", text, msg=name)

    def test_live_src_does_not_emit_checkpoint_stays_no_go(self) -> None:
        src = self._repo() / "backend" / "src" / "aerobim"
        hits: list[str] = []
        for path in src.rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            if "Checkpoint stays NO_GO" in text or "Checkpoint remains NO_GO" in text:
                hits.append(path.as_posix())
        self.assertEqual(hits, [])

    def test_tracked_paths_omit_private_names(self) -> None:
        listed = _git_ls_files()
        self.assertNotIn("SIGINEVICH", listed)
        self.assertNotIn("TRACKER_DMITRY", listed)
        self.assertNotIn("CHANNEL_CUSTOMER_MAX_PASS", listed)
        brand = "samo" + "let"
        self.assertNotIn(brand, listed.lower())
        self.assertEqual(_tracked_channel_brand_hits(), [])

    def test_contest_and_kitchen_paths_are_removed(self) -> None:
        forbidden = (
            "submission",
            "run-jury.bat",
            "run-jury.sh",
            "docs/TIER0_INDEX.md",
            "docs/techlab-alignment-2026.md",
            "docs/qa-defense-2026.md",
            "docs/GH_AGENT_BUS.md",
            "scripts/kitchen_denylist.py",
            "scripts/lint_claims.py",
            "scripts/scan_nda_gate_patterns.py",
            "backend/src/aerobim/tools/run_kt3_jury.py",
            "backend/src/aerobim/tools/verify_kt2_handoff.py",
            "backend/src/aerobim/tools/agent_bus.py",
        )
        for rel in forbidden:
            self.assertFalse(self._is_tracked(rel), msg=rel)

    def test_tracked_markdown_omits_ai_auditor_kitchen_fingerprints(self) -> None:
        listed = _git_ls_files("*.md")
        needles = (
            "ZCode",
            "rewrite-author-konkovdv",
            "эта машина",
            "Что делать ИИ дальше",
        )
        hits: list[str] = []
        repo = self._repo()
        for rel in listed.splitlines():
            rel = rel.strip().replace("\\", "/")
            if not rel:
                continue
            text = (repo / rel).read_text(encoding="utf-8")
            for needle in needles:
                if needle in text:
                    hits.append(f"{rel}: {needle}")
        self.assertEqual(hits, [])

    def test_github_community_health_files_exist(self) -> None:
        root = self._repo()
        for name in (
            "LICENSE",
            ".github/SECURITY.md",
            ".github/CONTRIBUTING.md",
            ".github/CODE_OF_CONDUCT.md",
            ".github/SUPPORT.md",
            ".github/MAINTAINERS.md",
            "CITATION.cff",
            ".github/CODEOWNERS",
            ".github/PULL_REQUEST_TEMPLATE.md",
        ):
            self.assertTrue((root / name).is_file(), msg=name)


if __name__ == "__main__":
    unittest.main()
