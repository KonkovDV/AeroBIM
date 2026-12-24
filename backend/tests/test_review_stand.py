"""Запуск страницы и двух файлов в корне: run-demo и start."""

from __future__ import annotations

import io
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import pytest

from aerobim.tools.run_live_review_smoke import (
    build_backend_env,
    ensure_frontend_dependencies,
    ensure_port_free,
    frontend_vite_installed,
    repo_root,
)
from aerobim.tools.run_review_stand import (
    default_storage_dir,
    print_stand_card,
    run_review_stand,
)
from aerobim.tools.seed_smoke_report import SMOKE_TENANT_ID

ROOT = repo_root()


def test_reports_of_the_page_live_in_their_own_folder() -> None:
    storage = default_storage_dir()
    assert storage == ROOT / ".local" / "review-stand"
    assert storage != ROOT / "backend" / "var" / "reports"


def test_the_page_opens_without_accounts_and_only_on_this_computer() -> None:
    env = build_backend_env(
        base_env={"PATH": "example", "AEROBIM_API_BEARER_TOKEN": "secret"},
        storage_dir=Path("c:/tmp/review-stand"),
        port=8080,
        frontend_origin="http://127.0.0.1:5173",
    )
    assert env["AEROBIM_ENV"] == env["AEROBIM_SIGNOFF_PROFILE"] == "development"
    assert env["AEROBIM_ALLOW_ANONYMOUS_DEV"] == "true"
    assert env["AEROBIM_API_TENANT_ID"] == SMOKE_TENANT_ID
    assert env["AEROBIM_HOST"] == "127.0.0.1"
    assert (env.get("AEROBIM_DEV_REVIEWER_TOKEN") or "").strip()
    assert "AEROBIM_API_BEARER_TOKEN" not in env


def test_the_card_says_what_to_press_and_how_to_stop() -> None:
    from aerobim.presentation.http.routes import demo  # noqa: F401  кнопка существует

    said = io.StringIO()
    with redirect_stdout(said):
        print_stand_card(
            frontend_url="http://127.0.0.1:5173",
            backend_url="http://127.0.0.1:8080",
            storage=Path("c:/tmp/review-stand"),
        )
    text = said.getvalue()
    label = "Загрузить учебный комплект"
    assert label in text
    assert f'demoSeed: "{label}"' in (ROOT / "frontend/src/lib/i18n/ru.ts").read_text("utf-8")
    assert "http://127.0.0.1:5173" in text and "Ctrl+C" in text


def test_the_port_of_another_tool_is_refused() -> None:
    with pytest.raises(ValueError):
        run_review_stand(frontend_port=3000)


def test_a_busy_port_is_explained_in_plain_words() -> None:
    with (
        patch("aerobim.tools.run_live_review_smoke.port_is_busy", return_value=True),
        pytest.raises(RuntimeError, match="Закройте прежний запуск"),
    ):
        ensure_port_free("127.0.0.1", 8080, role="Серверу")


def test_libraries_of_the_page_are_installed_once(tmp_path: Path) -> None:
    vite = tmp_path / "node_modules" / "vite"
    with (
        patch("aerobim.tools.run_live_review_smoke.frontend_dir", return_value=tmp_path),
        patch("aerobim.tools.run_live_review_smoke.shutil.which", return_value="npm"),
        patch("aerobim.tools.run_live_review_smoke.run_foreground_command") as npm_ci,
    ):
        assert not frontend_vite_installed(tmp_path)
        ensure_frontend_dependencies()
        npm_ci.assert_called_once()
        assert npm_ci.call_args.args[0][1] == "ci"
        assert npm_ci.call_args.kwargs["cwd"] == tmp_path
        vite.mkdir(parents=True)
        (vite / "package.json").write_text("{}", encoding="utf-8")
        ensure_frontend_dependencies()
        npm_ci.assert_called_once()


def test_missing_node_is_explained_and_offers_a_way_without_it(tmp_path: Path) -> None:
    with (
        patch("aerobim.tools.run_live_review_smoke.frontend_dir", return_value=tmp_path),
        patch("aerobim.tools.run_live_review_smoke.shutil.which", return_value=None),
        pytest.raises(RuntimeError, match=r"Node 22\.22\.2\+.*check_folder"),
    ):
        ensure_frontend_dependencies()


@pytest.mark.parametrize("name", ["run-demo.sh", "run-demo.bat"])
def test_first_run_installs_checks_and_shows_a_report(name: str) -> None:
    text = (ROOT / name).read_text(encoding="utf-8")
    for needed in (
        "-3.12 -m venv .venv" if name.endswith(".bat") else "python3.12 -m venv .venv",
        '-m pip install -q -e ".[raster]"',
        "-m aerobim.tools.check_local_launch",
        "-m aerobim.tools.demo_package --open",
        "-m aerobim.tools.check_folder",
        "https://www.python.org/downloads/",
        "sys.version_info[:2] != (3, 12)",
    ):
        assert needed in text, needed
    order = [
        text.index(step) for step in ("pip install -q -e", "check_local_launch", "demo_package")
    ]
    assert order == sorted(order)


@pytest.mark.parametrize("name", ["start.sh", "start.bat"])
def test_start_opens_the_page_from_the_installed_program(name: str) -> None:
    text = (ROOT / name).read_text(encoding="utf-8")
    assert "-m aerobim.tools.run_review_stand" in text
    assert "run-demo" in text and "Node 22.22.2+" in text


@pytest.mark.parametrize("name", ["run-demo.bat", "start.bat"])
def test_windows_files_are_ascii_with_windows_line_ends(name: str) -> None:
    """cmd.exe теряет метки goto в файлах UTF-8 и в файлах с концами строк Linux."""

    data = (ROOT / name).read_bytes()
    assert data.isascii()
    assert data.count(b"\n") == data.count(b"\r\n")
    attributes = (ROOT / ".gitattributes").read_text(encoding="utf-8")
    assert "*.bat text eol=crlf" in attributes and "*.sh text eol=lf" in attributes
