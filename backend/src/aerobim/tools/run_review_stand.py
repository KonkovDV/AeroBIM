"""Страница в браузере на этом компьютере: сервер программы и сама страница одной командой.

Отчёты копятся в папке ``.local/review-stand`` и переживают перезапуск. Доступ только с этого
компьютера, учётные записи не нужны. Для работы нескольких человек есть Docker: docs/install.md.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

from aerobim.tools.check_local_launch import emit_preflight
from aerobim.tools.run_live_review_smoke import (
    FIXED_BACKEND_PORT,
    FIXED_FRONTEND_PORT,
    backend_dir,
    backend_python_executable,
    build_backend_env,
    build_frontend_env,
    ensure_frontend_dependencies,
    ensure_port_free,
    frontend_dir,
    npm_command,
    reject_nextjs_frontend_port,
    terminate_process,
    wait_for_http_ok,
)
from aerobim.tools.seed_smoke_report import repo_root

DEFAULT_HOST = "127.0.0.1"


def default_storage_dir() -> Path:
    return repo_root() / ".local" / "review-stand"


def print_stand_card(*, frontend_url: str, backend_url: str, storage: Path) -> None:
    sys.stdout.write(
        "\n".join(
            [
                "",
                f"Страница открыта: {frontend_url}",
                "Нажмите «Загрузить учебный комплект» или добавьте свои файлы.",
                f"Отчёты лежат в папке {storage}. Сервер программы: {backend_url}",
                "Страница видна только на этом компьютере. Остановить: Ctrl+C.",
                "",
            ]
        )
    )
    sys.stdout.flush()


def run_review_stand(
    storage_dir: Path | None = None,
    host: str = DEFAULT_HOST,
    backend_port: int | None = None,
    frontend_port: int | None = None,
) -> None:
    target_storage = (storage_dir or default_storage_dir()).resolve()
    target_storage.mkdir(parents=True, exist_ok=True)
    selected_backend = backend_port if backend_port is not None else FIXED_BACKEND_PORT
    selected_frontend = frontend_port if frontend_port is not None else FIXED_FRONTEND_PORT
    reject_nextjs_frontend_port(selected_frontend)
    ensure_port_free(host, selected_backend, role="Серверу")
    ensure_port_free(host, selected_frontend, role="Странице")
    backend_url = f"http://{host}:{selected_backend}"
    frontend_url = f"http://{host}:{selected_frontend}"

    backend_env = build_backend_env(
        os.environ, target_storage, selected_backend, frontend_url, host=host
    )
    frontend_env = build_frontend_env(os.environ, backend_url)

    backend_process: subprocess.Popen[str] | None = None
    frontend_process: subprocess.Popen[str] | None = None
    try:
        backend_process = subprocess.Popen(
            [str(backend_python_executable()), "-m", "aerobim.main"],
            cwd=backend_dir(),
            env=backend_env,
            text=True,
        )
        wait_for_http_ok(f"{backend_url}/health")
        ensure_frontend_dependencies(env=frontend_env)
        frontend_process = subprocess.Popen(
            [
                npm_command(),
                "run",
                "dev",
                "--",
                "--host",
                host,
                "--port",
                str(selected_frontend),
                "--strictPort",
            ],
            cwd=frontend_dir(),
            env=frontend_env,
            text=True,
        )
        wait_for_http_ok(frontend_url)
        print_stand_card(
            frontend_url=frontend_url,
            backend_url=backend_url,
            storage=target_storage,
        )
        while True:
            if backend_process.poll() is not None:
                raise RuntimeError("Сервер программы остановился. Причина выше.")
            if frontend_process.poll() is not None:
                raise RuntimeError("Страница остановилась. Причина выше.")
            time.sleep(0.5)
    except KeyboardInterrupt:
        sys.stdout.write("Останавливаю.\n")
        sys.stdout.flush()
    finally:
        terminate_process(frontend_process)
        terminate_process(backend_process)


def main() -> int:
    parser = argparse.ArgumentParser(description="Открыть страницу AeroBIM на этом компьютере.")
    parser.add_argument("--storage-dir", type=Path, default=None, help="где хранить отчёты")
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--backend-port", type=int, default=None)
    parser.add_argument("--frontend-port", type=int, default=None)
    args = parser.parse_args()
    if emit_preflight(stream=sys.stderr, page=True) == 2:
        return 2
    try:
        run_review_stand(
            storage_dir=args.storage_dir,
            host=args.host,
            backend_port=args.backend_port,
            frontend_port=args.frontend_port,
        )
    except (RuntimeError, TimeoutError) as problem:
        sys.stderr.write(f"{problem}\n")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
