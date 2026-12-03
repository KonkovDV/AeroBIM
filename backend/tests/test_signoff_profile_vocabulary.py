"""RTA-01: one sign-off profile vocabulary, and a typo never opens the contour."""

from __future__ import annotations

import ast
import os
from pathlib import Path
from unittest import mock

import pytest

from aerobim.application.services.capability_policy import (
    build_signoff_policy,
    normalize_signoff_profile,
)
from aerobim.core.config.settings import Settings
from aerobim.core.config.signoff_profiles import (
    CLOSED_EGRESS_PROFILES,
    CUSTOMER_FACING_PROFILES,
    CUSTOMER_HARD_PROFILES,
    HONEST_SCOPE_PROFILES,
    SIGNOFF_PROFILE_NAMES,
    SOFT_PROFILES,
    UnknownSignOffProfileError,
    resolve_signoff_profile,
)
from aerobim.tools.check_local_launch import check_signoff
from aerobim.tools.vlm_smoke_gate import smoke_signoff_blocks_external

_SRC = Path(__file__).resolve().parents[1] / "src" / "aerobim"
_VOCABULARY_MODULE = _SRC / "core" / "config" / "signoff_profiles.py"


def _settings(profile: str) -> Settings:
    return Settings(
        application_name="aerobim-test",
        environment="development",
        host="127.0.0.1",
        port=8080,
        storage_dir=Path("var/test-storage"),
        debug=False,
        signoff_profile=profile,
    )


_TYPOS = ("prodaction", "customer_pilot_v2", "pilot-dmo", "custmer_pilot", "production2")


def test_families_partition_the_vocabulary() -> None:
    assert SOFT_PROFILES | CUSTOMER_FACING_PROFILES == set(SIGNOFF_PROFILE_NAMES)
    assert not SOFT_PROFILES & CUSTOMER_FACING_PROFILES
    assert CUSTOMER_FACING_PROFILES == CUSTOMER_HARD_PROFILES | HONEST_SCOPE_PROFILES
    assert CLOSED_EGRESS_PROFILES == CUSTOMER_FACING_PROFILES


@pytest.mark.parametrize("name", SIGNOFF_PROFILE_NAMES)
def test_canonical_names_resolve_to_themselves(name: str) -> None:
    assert resolve_signoff_profile(name) == name
    assert resolve_signoff_profile(f"  {name.upper()} ") == name


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("customer-pilot", "customer_pilot"),
        ("Customer Pilot", "customer_pilot"),
        ("pilot-demo", "customer_pilot_demo"),
        ("prod", "production"),
        ("agr_2026", "moscow_agr_2026"),
        ("test", "development"),
    ],
)
def test_spelling_variants_resolve(raw: str, expected: str) -> None:
    assert resolve_signoff_profile(raw) == expected


@pytest.mark.parametrize("raw", [None, "", "   "])
def test_unset_value_takes_the_caller_default(raw: str | None) -> None:
    assert resolve_signoff_profile(raw) == "development"
    assert resolve_signoff_profile(raw, default="production") == "production"


@pytest.mark.parametrize("raw", _TYPOS)
def test_unknown_spelling_raises_everywhere(raw: str) -> None:
    with pytest.raises(UnknownSignOffProfileError):
        resolve_signoff_profile(raw)
    with pytest.raises(UnknownSignOffProfileError):
        normalize_signoff_profile(raw)
    with pytest.raises(UnknownSignOffProfileError):
        build_signoff_policy(profile=raw)


@pytest.mark.parametrize("raw", _TYPOS)
def test_settings_refuse_to_boot_on_a_typo_even_in_development(raw: str) -> None:
    env = {"AEROBIM_ENV": "development", "AEROBIM_SIGNOFF_PROFILE": raw}
    with mock.patch.dict(os.environ, env, clear=False):
        with pytest.raises(RuntimeError, match="AEROBIM_SIGNOFF_PROFILE"):
            Settings.from_env()


@pytest.mark.parametrize("raw", ["customer-pilot", *_TYPOS])
def test_vlm_smoke_gate_stays_closed_on_a_typo(raw: str) -> None:
    with mock.patch.dict(os.environ, {"AEROBIM_SIGNOFF_PROFILE": raw}, clear=False):
        assert smoke_signoff_blocks_external() is not None


def test_launch_check_reports_an_unknown_profile_as_fatal() -> None:
    checks = check_signoff({"AEROBIM_SIGNOFF_PROFILE": "prodaction"})
    assert any(check.level == "fatal" and not check.ok for check in checks)


@pytest.mark.parametrize("profile", sorted(CUSTOMER_FACING_PROFILES))
def test_customer_facing_profiles_require_a_reviewer_for_expert_hitl(profile: str) -> None:
    settings = _settings(profile)
    assert settings.enforce_hitl_reviewer_auth is True
    assert settings.require_hitl_reviewer_roles is True
    assert settings.enforce_norm_pack_rbac is True


@pytest.mark.parametrize("profile", sorted(SOFT_PROFILES))
def test_soft_profiles_keep_reviewer_rules_off_without_lab_sso(profile: str) -> None:
    settings = _settings(profile)
    assert settings.enforce_norm_pack_rbac is False


def _profile_literals(node: ast.AST) -> list[str]:
    if not isinstance(node, ast.Set | ast.List | ast.Tuple):
        return []
    return [
        element.value
        for element in node.elts
        if isinstance(element, ast.Constant) and element.value in SIGNOFF_PROFILE_NAMES
    ]


def test_profile_families_are_spelled_only_in_the_vocabulary_module() -> None:
    """A second copy of a family is how a profile ends up in one list and not the other."""

    offenders: list[str] = []
    for path in sorted(_SRC.rglob("*.py")):
        if path == _VOCABULARY_MODULE:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if len(_profile_literals(node)) >= 2:
                rel = path.relative_to(_SRC).as_posix()
                offenders.append(f"{rel}:{getattr(node, 'lineno', '?')}")
    assert not offenders, offenders
