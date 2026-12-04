"""Honesty lock: RT-001/002/003 + ODA/MEP/OIDC stay customer-gated / stub-honest.

Public surfaces keep the stage statement and the tree stays programme-neutral.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from aerobim.core.config.settings import Settings
from aerobim.core.di.tokens import Tokens
from aerobim.domain.architecture import PrecisionClaim, precision_claim_publishable_with_agreement
from aerobim.domain.cad_ingest import NATIVE_DWG_ODA_ENABLED_NO_SDK_REASON
from aerobim.domain.checkpoint import (
    SPEECH_FORMULA_EN,
    SPEECH_FORMULA_MARKERS,
    SPEECH_FORMULA_RU,
)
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
        # Without allowlist → no open redirect draft.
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


class ProxyRehearsalHonestyTests(unittest.TestCase):
    def test_tz_proxy_rehearsal_doc_stays_no_go(self) -> None:
        path = _REPO / "docs" / "evidence" / "tz-proxy-rehearsal-2026-08.md"
        self.assertTrue(path.is_file())
        text = path.read_text(encoding="utf-8")
        self.assertIn("closes_rt001: false", text)
        self.assertIn("closes_rt002: false", text)
        self.assertIn("closes_rt003: false", text)
        self.assertIn("GO", text)
        self.assertIn("customer_go", text)
        self.assertIn("Messick", text)
        self.assertNotIn("closes_rt001: true", text)


class PublicSurfaceHonestyTests(unittest.TestCase):
    def test_claim_boundary_carries_the_stage_statement_verbatim(self) -> None:
        text = (_REPO / "docs" / "pilot-claim-boundary-2026.md").read_text(encoding="utf-8")
        self.assertIn(SPEECH_FORMULA_RU, text)
        for marker in SPEECH_FORMULA_MARKERS:
            self.assertIn(marker, text)

    def test_readme_names_the_fixture_finding_in_plain_words(self) -> None:
        ru = (_REPO / "README.ru.md").read_text(encoding="utf-8")
        self.assertIn("находку с доказательствами на учебном комплекте", ru)
        self.assertNotIn("finding на fixture", ru)
        self.assertNotIn("fail-closed доказатель", ru)

    def test_readme_is_a_product_page_not_a_status_memo(self) -> None:
        for name in ("README.md", "README.ru.md"):
            text = (_REPO / name).read_text(encoding="utf-8")
            for marker in (
                "customer_go",
                "## Checkpoint",
                SPEECH_FORMULA_RU,
                SPEECH_FORMULA_EN,
            ):
                self.assertNotIn(marker, text, msg=f"{name}: {marker[:40]}")
            self.assertIn("NOT_VERIFIED", text, msg=name)

    def test_claim_boundary_checkpoint_is_go_not_product_no_go(self) -> None:
        boundary = (_REPO / "docs" / "pilot-claim-boundary-2026.md").read_text(encoding="utf-8")
        self.assertIn("**Checkpoint:** **`GO`**", boundary)
        for name in ("README.md", "README.ru.md"):
            text = (_REPO / name).read_text(encoding="utf-8")
            self.assertNotIn("## Checkpoint: `NO_GO`", text, msg=name)
            self.assertNotIn("Checkpoint stays `NO_GO`", text, msg=name)
            self.assertNotIn("Checkpoint — `NO_GO`", text, msg=name)
            self.assertNotIn("RT-003c/d", text, msg=name)

    def test_live_src_does_not_emit_checkpoint_stays_no_go(self) -> None:
        hits: list[str] = []
        for path in (_REPO / "backend" / "src" / "aerobim").rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            if "Checkpoint stays NO_GO" in text or "Checkpoint remains NO_GO" in text:
                hits.append(path.as_posix())
        self.assertEqual(hits, [])

    def test_public_surfaces_omit_denylist_literals(self) -> None:
        import sys

        scripts = _REPO / "scripts"
        sys.path.insert(0, str(scripts))
        try:
            from kitchen_denylist import denylist_materialized, load_tokens, verify_pin
        finally:
            if sys.path and sys.path[0] == str(scripts):
                sys.path.pop(0)
        if not denylist_materialized():
            self.skipTest(
                "kitchen denylist not materialized (GitHub secrets or .local); "
                "fail-closed production path is unchanged"
            )
        tokens = load_tokens()
        verify_pin(tokens)
        hits: list[str] = []
        for rel in _PUBLIC_SURFACES:
            path = _REPO / rel
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8")
            if any(token in text for token in tokens):
                hits.append(rel)
        self.assertEqual(hits, [])

    def test_public_surfaces_omit_local_pytest_count(self) -> None:
        for rel in ("README.md", "README.ru.md", "docs/README.md"):
            text = (_REPO / rel).read_text(encoding="utf-8")
            self.assertNotIn("2259", text, msg=rel)

    def test_acceptance_profile_stays_unsigned(self) -> None:
        path = _REPO / "docs" / "partners" / "CUSTOMER_ACCEPTANCE_PROFILE_V0_1_2026_08_15.md"
        text = path.read_text(encoding="utf-8")
        self.assertIn("closes_rt001: false", text)
        self.assertIn("closes_rt002: false", text)
        self.assertIn("unsigned", text)
        self.assertIn("customer_pack_hash", text)
        self.assertNotIn("closes_rt001: true", text)
        self.assertNotIn("closes_rt002: true", text)

    def test_data_statement_does_not_close_rt001(self) -> None:
        path = _REPO / "docs" / "evidence" / "DATA_STATEMENT_2026_08.md"
        text = path.read_text(encoding="utf-8")
        self.assertIn("closes_rt001: false", text)
        self.assertIn("never customer evidence", text)
        self.assertIn("NOT_RUN", text)
        self.assertNotIn("closes_rt001: true", text)

    def test_clash_slice_counts_six_planted_pairs(self) -> None:
        text = (
            _REPO / "docs" / "evidence" / "clash-measurement-slice-2026-08" / "README.md"
        ).read_text(encoding="utf-8")
        self.assertIn("n=6", text)
        self.assertNotIn("n=5 (AABB", text)
        self.assertNotIn("at n=5", text)

    def test_pilot_protocol_states_go_and_customer_go_false(self) -> None:
        protocol = (_REPO / "docs" / "pilot-protocol-customer-2026.md").read_text(encoding="utf-8")
        self.assertNotIn("checkpoint remains **NO_GO**", protocol)
        self.assertIn("regulatory_measurement_mvp", protocol)
        self.assertIn("customer_go` stays **false**", protocol)


_REPO = Path(__file__).resolve().parents[2]

_PUBLIC_SURFACES = (
    "README.md",
    "README.ru.md",
    "presentation/README.md",
    "docs/README.md",
    "docs/pilot-claim-boundary-2026.md",
    "docs/capability-claim-matrix-2026.md",
)

# Escaped on purpose: the guard must not plant the names it keeps out.
_TRACE_ANY_CASE = (
    "\u0441\u0430\u043c\u043e\u043b[\u0435\u0451]\u0442",
    "samo" + "l(?:e|yo)t",
    "\u0442\u0435\u0445\u043b\u0430\u0431",
    "tech" + r"[\s_-]?lab",
    "\u0436\u044e\u0440\u0438",
    r"(?<![a-z])ju" + r"ry(?![a-z])",
    r"i\.mos" + "cow",
    r"(?<!\w)\u043b\u044d\u0442\u0438(?!\w)",
    r"(?<!\w)(?:\u043a\u0442|kt)\s?#\s?[1-4]",
    r"demo[\s_-]?day",
    r"\u0434\u0435\u043c\u043e[\s-]?\u0434(?:\u0435\u043d\u044c|\u043d)",
    "\u043d\u043e\u0432\u0430\u0442\u043e\u0440",
    "\u043a\u043e\u043d\u043a\u0443\u0440\u0441",
)
_TRACE_EXACT_CASE = (
    r"(?<![\w-])\u041c\u0418\u041a(?![\w-])",
    r"(?<![\w-])M" + r"IK(?![\w-])",
    "SAM" + r"-(?:TYP|AR)\b",
    r"(?<![\w.])1" + r"0D(?![\w])",
)
_TRACE_PATH_ONLY = (r"(?<![a-z0-9])k" + r"t[1-4](?![0-9])",)
# The MinStroy XSD spells an official unit of measure with the same stem.
_TRACE_ALLOW_PREFIXES = ("samples/xsd/minstroy/",)


def _programme_trace_hits() -> list[str]:
    """Tracked paths and text name no programme, panel or channel customer."""
    any_case = re.compile("|".join(_TRACE_ANY_CASE), re.IGNORECASE)
    exact_case = re.compile("|".join(_TRACE_EXACT_CASE))
    path_only = re.compile("|".join(_TRACE_PATH_ONLY), re.IGNORECASE)
    hits: list[str] = []
    for rel in _git_ls_files("-z").split("\0"):
        rel = rel.strip().replace("\\", "/")
        if not rel or rel.startswith(_TRACE_ALLOW_PREFIXES):
            continue
        if any_case.search(rel) or exact_case.search(rel) or path_only.search(rel):
            hits.append(rel)
            continue
        path = _REPO / rel
        try:
            data = path.read_bytes()
        except OSError:
            continue
        if b"\0" in data[:8192]:
            continue
        text = data.decode("utf-8", errors="replace")
        for rx in (any_case, exact_case):
            match = rx.search(text)
            if match:
                line = text.count("\n", 0, match.start()) + 1
                hits.append(f"{rel}:{line}")
                break
    return hits


def _git_ls_files(*args: str) -> str:
    git = shutil.which("git")
    if not git:
        raise unittest.SkipTest("git executable not found")
    # Windows consoles decode subprocess text as cp1251. git ls-files can emit a
    # path byte outside that page; the scan is for ASCII tokens, so a bad byte
    # must not abort the check.
    return subprocess.check_output(
        [git, "ls-files", *args],
        cwd=_REPO,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


class RepositoryHygieneTests(unittest.TestCase):
    def _is_tracked(self, rel: str) -> bool:
        return bool(_git_ls_files("--", rel).strip())

    def test_operator_kitchen_is_unpublished_from_git(self) -> None:
        forbidden = (
            "scripts/rewrite-author-konkovdv.sh",
            "scripts/git_commit.ps1",
            "scripts/fix_b5690_github_uid.ps1",
            "docs/architecture/ARCHITECTURE_REVIEW_BRIEF_2026_08.md",
            "docs/architecture/YANDEX_AI_STUDIO_AEROBIM_DEEP_ANALYSIS_2026_08_03.md",
            "docs/architecture/WORLD_PRACTICES_LITERATURE_REFRESH_2026_07_28.md",
            "docs/ai/LLM_COMPARATIVE_BENCHMARK.md",
            "docs/pilot/HARNESS_AND_DEMO_RUNBOOK_2026.md",
            "docs/partners/LETTER_OF_INTEREST_CUSTOMER_TEMPLATE_2026_08.md",
            "docs/evidence/runtime-baseline-wave-a-windows-2026-08-15.md",
            "docs/quality/RED_TEAM_REAUDIT2_2026_08_16.md",
            "docs/quality/RED_TEAM_ATOMIC4_2026_08_16.md",
            "docs/quality/RED_TEAM_ATOMIC5_2026_08_16.md",
            "docs/evidence/DATASET_HUNT_LOG_2026_08.md",
            "scripts/bootstrap_claims_allow_file.py",
            "docs/quality/OWNER_AI_PLAN_EXECUTION_2026_08_27.md",
            "docs/OWNER_ACTIONS_2026_09.md",
            "docs/quality/FRONTEND_DEVELOPMENT_PLAN_2026_09.md",
            "docs/ai/ACADEMIC_LIT_RADAR.md",
            "docs/ai/ACADEMIC_COAUTHOR.md",
            "backend/src/aerobim/tools/run_it_mentor_stand.py",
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
        for rel in listed.splitlines():
            rel = rel.strip().replace("\\", "/")
            if not rel:
                continue
            text = (_REPO / rel).read_text(encoding="utf-8")
            for needle in needles:
                if needle in text:
                    hits.append(f"{rel}: {needle}")
        self.assertEqual(hits, [])

    def test_github_community_health_files_exist(self) -> None:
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
            self.assertTrue((_REPO / name).is_file(), msg=name)

    def test_tracked_tree_stays_programme_neutral(self) -> None:
        self.assertEqual(_programme_trace_hits(), [])


if __name__ == "__main__":
    unittest.main()
