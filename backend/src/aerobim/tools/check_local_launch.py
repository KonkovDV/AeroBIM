"""Проверить, что на этом компьютере программа запустится.

    python -m aerobim.tools.check_local_launch            для проверки папки с файлами
    python -m aerobim.tools.check_local_launch --page     ещё и для страницы в браузере

Печатает только то, что мешает. Код возврата 2: запускать бесполезно, пока не исправлено.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import platform
import shutil
import socket
import subprocess
import sys
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal, TextIO

from aerobim.core.config.signoff_profiles import (
    CUSTOMER_HARD_PROFILES,
    UnknownSignOffProfileError,
    resolve_signoff_profile,
)
from aerobim.tools.seed_smoke_report import repo_root

Level = Literal["fatal", "warn", "info"]

_LEVELS = {"fatal": "ОШИБКА", "warn": "внимание"}
_CORE_MODULES = ("aerobim", "ifcopenshell", "ifctester", "pypdfium2")
_RASTER_MODULES = ("rapidocr", "onnxruntime")
_SAMPLES = (
    "samples/packages/house-with-errors",
    "samples/ids/walls-multi-entity.ids",
    "samples/ifc/walls-multi-entity-spatial.ifc",
)
_DEV_ENV = frozenset({"", "development", "dev", "test"})
_NODE = (22, 22, 2)
_INSTALL = 'pip install -e ".[raster]" в папке backend'


@dataclass(frozen=True)
class Check:
    id: str
    ok: bool
    level: Level
    message: str


def _good(name: str, message: str) -> Check:
    return Check(name, True, "info", message)


def _module_present(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError, ModuleNotFoundError):
        return False


def check_python(*, version_info: tuple[int, int], executable: str) -> list[Check]:
    version = f"{version_info[0]}.{version_info[1]}"
    if version_info < (3, 12):
        message = (
            f"Нужен Python 3.12, а запущен {version}. Поставьте его с python.org, "
            "не из Microsoft Store, и удалите папку backend/.venv."
        )
        found = Check("python_version", False, "fatal", message)
    elif version_info != (3, 12):
        message = f"Программа проверяется на Python 3.12, а запущен {version}."
        found = Check("python_version", False, "warn", message)
    else:
        found = _good("python_version", "Python 3.12")
    if "WindowsApps" not in executable.replace("/", "\\"):
        return [found]
    message = (
        "Это заглушка Python из Microsoft Store. Поставьте Python 3.12 с python.org "
        "и запускайте его командой py -3.12."
    )
    return [found, Check("python_store_stub", False, "fatal", message)]


def check_signoff(env: Mapping[str, str]) -> list[Check]:
    raw = (env.get("AEROBIM_SIGNOFF_PROFILE") or "").strip()
    try:
        profile = resolve_signoff_profile(raw, default="development") if raw else ""
    except UnknownSignOffProfileError:
        message = f"Профиля AEROBIM_SIGNOFF_PROFILE={raw} нет, сервер с ним не запустится."
        return [Check("signoff_profile", False, "fatal", message)]
    if profile in CUSTOMER_HARD_PROFILES:
        message = (
            f"AEROBIM_SIGNOFF_PROFILE={profile} требует настроек закрытого контура. "
            "Для первого запуска уберите эту переменную."
        )
        checks = [Check("signoff_profile", False, "fatal", message)]
    else:
        checks = [_good("signoff_profile", f"профиль {profile or 'development'}")]
    name = (env.get("AEROBIM_ENV") or "").strip().lower()
    if name not in _DEV_ENV:
        message = f"AEROBIM_ENV={name} включает боевой режим. Для первого запуска уберите её."
        checks.append(Check("aerobim_env", False, "fatal", message))
    return checks


def check_core_imports() -> list[Check]:
    missing = [name for name in _CORE_MODULES if not _module_present(name)]
    if missing:
        message = f"Не установлено: {', '.join(missing)}. Выполните {_INSTALL}."
        checks = [Check("core_imports", False, "fatal", message)]
    else:
        checks = [_good("core_imports", "библиотеки на месте")]
    missing = [name for name in _RASTER_MODULES if not _module_present(name)]
    if missing:
        message = f"Сканы и картинки не прочитаются: нет {', '.join(missing)}. Нужно {_INSTALL}."
        checks.append(Check("raster_extra", False, "warn", message))
    return checks


def check_ifcopenshell_import(*, import_ok: bool | None = None, error: str = "") -> Check:
    if import_ok is None:
        try:
            importlib.import_module("ifcopenshell")
            import_ok = True
        except Exception as problem:
            import_ok, error = False, f"{type(problem).__name__}: {problem}"
    if import_ok:
        return _good("ifcopenshell_import", "модели IFC открываются")
    message = (
        f"Библиотека IfcOpenShell не загрузилась ({error}). В Windows поставьте "
        "Microsoft VC++ 2015-2022 x64 и запустите run-demo.bat ещё раз."
    )
    return Check("ifcopenshell_import", False, "fatal", message)


def check_samples(root: Path) -> Check:
    missing = [name for name in _SAMPLES if not (root / name).exists()]
    if not missing:
        return _good("samples", "учебные файлы на месте")
    message = f"Нет учебных файлов: {', '.join(missing)}. Скачайте репозиторий целиком."
    return Check("samples", False, "fatal", message)


def check_venv_interpreter(*, in_venv: bool) -> Check:
    if in_venv:
        return _good("venv", "отдельное окружение Python")
    message = (
        "Запущен общий Python компьютера. Окружение программы создаёт run-demo.bat (run-demo.sh)."
    )
    return Check("venv", False, "warn", message)


def check_windows(
    *,
    root: Path,
    is_windows: bool,
    machine: str,
    uvloop_present: bool,
    py_launcher_text: str | None,
    long_paths_enabled: bool | None,
) -> list[Check]:
    if not is_windows:
        return []
    checks: list[Check] = []

    def warn(name: str, message: str, level: Level = "warn") -> None:
        checks.append(Check(name, False, level, message))

    if machine.lower().replace("-", "") not in {"amd64", "x86_64", "x64"}:
        warn("windows_arch", f"Процессор {machine}: программа проверялась только на x64.")
    if any(ord(char) > 127 or char == " " for char in str(root)):
        warn("repo_path", "В пути к папке есть пробелы или русские буквы. Надёжнее C:\\AeroBIM.")
    if len(str(root)) > 90:
        warn("repo_path_length", "Путь к папке длинный, Windows может его обрезать.")
    if long_paths_enabled is False:
        warn("windows_long_paths", "Длинные пути выключены: держите программу в коротком пути.")
    default = next((line for line in (py_launcher_text or "").splitlines() if "*" in line), "")
    if default and "3.12" not in default:
        warn("py_launcher_default", "Команда py запускает другой Python. Пишите py -3.12.")
    if uvloop_present:
        message = (
            "Установлены библиотеки для Linux (uvloop). В Windows нужен файл "
            "requirements-win-lock.txt, а не requirements-lock.txt."
        )
        warn("uvloop_on_windows", message, "fatal")
    else:
        checks.append(_good("uvloop_on_windows", "библиотеки для Windows"))
    return checks


def check_page(
    *, npm_path: str | None, node_version: str | None, ports_busy: Mapping[int, bool]
) -> list[Check]:
    if npm_path is None:
        message = "Для страницы нужен Node 22.22.2+ с nodejs.org. Проверке папки он не нужен."
        checks = [Check("npm", False, "fatal", message)]
    else:
        checks = [_good("npm", npm_path)]
    if node_version:
        digits = (node_version.lstrip("v").split(".") + ["0", "0"])[:3]
        known = all(part.isdigit() for part in digits)
        if not known or tuple(map(int, digits)) < _NODE:
            message = f"Установлен Node {node_version}, а нужен Node 22.22.2+."
            checks.append(Check("node_version", False, "fatal", message))
        else:
            checks.append(_good("node_version", f"Node {node_version}"))
    for port, busy in ports_busy.items():
        if busy:
            message = f"Порт {port} занят. Закройте прежний запуск программы или контейнер Docker."
            checks.append(Check(f"port_{port}", False, "fatal", message))
    return checks


def check_ports_without_page(ports_busy: Mapping[int, bool]) -> list[Check]:
    if not ports_busy.get(8080):
        return []
    message = (
        "Порт 8080 занят, часто это оставшийся контейнер Docker. Проверке папки он не нужен, "
        "а страница не откроется, пока порт не освободится."
    )
    return [Check("port_8080", False, "warn", message)]


def collect_checks(
    *,
    env: Mapping[str, str],
    version_info: tuple[int, int],
    executable: str,
    root: Path,
    is_windows: bool,
    page: bool = False,
    py_launcher_text: str | None = None,
    long_paths_enabled: bool | None = None,
    npm_path: str | None = None,
    node_version: str | None = None,
    ports_busy: Mapping[int, bool] | None = None,
    uvloop_present: bool | None = None,
    in_venv: bool = True,
    machine: str = "AMD64",
    ifcopenshell_ok: bool | None = True,
    ifcopenshell_error: str = "",
) -> list[Check]:
    busy = ports_busy or {}
    return [
        *check_python(version_info=version_info, executable=executable),
        *check_signoff(env),
        *check_core_imports(),
        check_ifcopenshell_import(import_ok=ifcopenshell_ok, error=ifcopenshell_error),
        check_samples(root),
        check_venv_interpreter(in_venv=in_venv),
        *check_windows(
            root=root,
            is_windows=is_windows,
            machine=machine,
            uvloop_present=_module_present("uvloop") if uvloop_present is None else uvloop_present,
            py_launcher_text=py_launcher_text,
            long_paths_enabled=long_paths_enabled,
        ),
        *(
            check_page(npm_path=npm_path, node_version=node_version, ports_busy=busy)
            if page
            else check_ports_without_page(busy)
        ),
    ]


def worst_exit(checks: Sequence[Check]) -> int:
    levels = {item.level for item in checks if not item.ok}
    return 2 if "fatal" in levels else 1 if "warn" in levels else 0


def _output_of(command: Sequence[str]) -> str | None:
    try:
        done = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return f"{done.stdout or ''}{done.stderr or ''}".strip() or None


def _long_paths_enabled() -> bool | None:
    # sys.platform, а не os.name: иначе mypy в Linux считает ветку Windows недостижимой.
    if sys.platform != "win32":
        return None
    import winreg

    key_name = r"SYSTEM\CurrentControlSet\Control\FileSystem"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_name) as key:
            value, _ = winreg.QueryValueEx(key, "LongPathsEnabled")
    except OSError:
        return None
    return bool(value)


def _ports_busy(ports: Sequence[int]) -> dict[int, bool]:
    busy: dict[int, bool] = {}
    for port in ports:
        with socket.socket() as probe:
            probe.settimeout(0.25)
            busy[port] = probe.connect_ex(("127.0.0.1", port)) == 0
    return busy


def live_checks(*, page: bool = False) -> list[Check]:
    return collect_checks(
        env=os.environ,
        version_info=sys.version_info[:2],
        executable=sys.executable,
        root=repo_root(),
        is_windows=os.name == "nt",
        page=page,
        py_launcher_text=_output_of(["py", "-0p"]) if os.name == "nt" else None,
        long_paths_enabled=_long_paths_enabled(),
        npm_path=shutil.which("npm.cmd") or shutil.which("npm"),
        node_version=_output_of(["node", "-v"]) if page else None,
        ports_busy=_ports_busy((8080, 5173) if page else (8080,)),
        in_venv=sys.prefix != sys.base_prefix,
        machine=platform.machine(),
        ifcopenshell_ok=None,
    )


def emit_preflight(
    *, stream: TextIO, page: bool = False, checks: Sequence[Check] | None = None
) -> int:
    items = list(checks if checks is not None else live_checks(page=page))
    for item in items:
        if not item.ok:
            stream.write(f"{_LEVELS[item.level]}: {item.message} [{item.id}]\n")
    stream.flush()
    return worst_exit(items)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Проверить, что программа запустится.")
    parser.add_argument("--page", action="store_true", help="проверить и запуск страницы")
    parser.add_argument("--json", action="store_true", help="напечатать все проверки в JSON")
    args = parser.parse_args(argv)
    checks = live_checks(page=args.page)
    code = worst_exit(checks)
    if args.json:
        payload = {"exit": code, "checks": [asdict(item) for item in checks]}
        sys.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    else:
        emit_preflight(stream=sys.stderr, checks=checks)
        if code != 2:
            sys.stdout.write("Компьютер готов к запуску.\n")
    return 2 if code == 2 else 0


if __name__ == "__main__":
    raise SystemExit(main())
