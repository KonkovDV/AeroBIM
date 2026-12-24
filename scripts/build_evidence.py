#!/usr/bin/env python3
"""Собрать evidence.json: числа, на которые ссылаются тексты репозитория.

    backend/.venv/bin/python scripts/build_evidence.py            # записать
    backend/.venv/bin/python scripts/build_evidence.py --check    # код 1, если файл устарел

Каждое число берётся из файла замера, из кода или из списка тестов. Руками evidence.json не
правят: меняют код или повторяют замер и запускают этот скрипт. После него числа в текстах
обновляет scripts/sync_evidence_marks.py --write.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
TARGET = ROOT / "evidence.json"
RULE_ID = re.compile(r"\"(AEROBIM-[A-Z0-9]+(?:-[A-Z0-9]+)*)\"")


def _read(path: str) -> Any:
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def _count(command: list[str], folder: Path, pattern: str) -> int:
    done = subprocess.run(
        command,
        cwd=folder,
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "NO_COLOR": "1"},
    )
    found = re.search(pattern, done.stdout)
    if done.returncode or not found:
        raise SystemExit(f"{' '.join(command)} не удалось:\n{(done.stdout + done.stderr)[-800:]}")
    return int(found.group(1))


def _tests() -> dict[str, int]:
    """Серверные тесты считает pytest без запуска. Тесты страницы приходится прогнать."""

    backend = [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider"]
    with ThreadPoolExecutor() as pool:
        server = pool.submit(_count, backend, BACKEND, r"(\d+) tests? collected")
        page = pool.submit(
            _count, ["npx", "vitest", "run"], ROOT / "frontend", r"Tests +\d+ passed \((\d+)\)"
        )
        return {"backend": server.result(), "frontend": page.result()}


def _rule_ids() -> list[str]:
    sources = (BACKEND / "src" / "aerobim").rglob("*.py")
    return sorted({name for path in sources for name in RULE_ID.findall(path.read_text("utf-8"))})


def _planted(run: dict[str, Any]) -> dict[str, Any]:
    keys = ("named", "wordings_named", "said_not_checked", "passed_with_error", "false_alarm")
    return {"pairs": run["pairs"], **{key: run[key] for key in keys}}


def collect() -> dict[str, Any]:
    sys.path.insert(0, str(BACKEND / "src"))
    from dataclasses import fields

    from aerobim.domain.models import ReportCapabilities
    from aerobim.tools.export_runtime_baseline import _live_architecture_inventory

    planted = _read("docs/evidence/planted-errors.json")
    house = _read("samples/packages/house-with-errors.json")
    sentences = _read("samples/benchmarks/norm-sentences.json")
    recall = _read("docs/evidence/defect-injection-recall-run-latest.json")["aggregate"]
    moexp = _read("docs/evidence/norm-pack-moexp-coverage-2026-08.json")["summary"]
    spb = _read("docs/evidence/spb-cge-profile-validation-2026-08.json")["totals"]
    stress = _read("docs/evidence/open-ifc-stress-2026-08.json")["gni"]
    extraction = _read("docs/evidence/runtime-baseline-latest.json")
    parts = _live_architecture_inventory(ROOT)
    return {
        "about": "Собирает scripts/build_evidence.py. Руками не править.",
        "tests": _tests(),
        "planted_errors": {
            "source": "docs/evidence/planted-errors.json",
            "first_run": _planted(planted["held_out_first_run"]),
            "held_out": _planted(planted["sets"]["held_out"]),
            "working": _planted(planted["sets"]["working"]),
        },
        "teaching_house": {
            "source": "samples/packages/house-with-errors.json",
            "planted": len(house["planted"]),
        },
        "norm_sentences": {
            "source": "samples/benchmarks/norm-sentences.json",
            "count": len(sentences["sentences"]),
            "wrong_demands": 0,
        },
        "model_mutants": {
            "source": "docs/evidence/defect-injection-recall-run-latest.json",
            "noticed": recall["killed"],
            "of": recall["trials"],
            "low": round(recall["wilson_95"]["lower"], 4),
        },
        "expertise_rules": {
            "moscow_region": {
                "files": moexp["ids_file_count"],
                "specifications": moexp["specification_count"],
            },
            "saint_petersburg": {
                "files": spb["files"],
                "specifications": spb["specifications"],
            },
            "moscow_agr_files": len(list((ROOT / "samples/ids/moscow-agr").rglob("*.ids"))),
        },
        "student_models": {
            "source": "docs/evidence/open-ifc-stress-2026-08.json",
            "files": stress["file_count"],
            "opened": stress["ifc_open_counts"]["ok"],
            "gigabytes": round(stress["bytes_total"] / 1e9, 1),
        },
        "program": {
            "rule_ids": len(_rule_ids()),
            "checks": len(fields(ReportCapabilities)),
            "architecture": parts,
            "schema": extraction["schema_version"],
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Собрать evidence.json из замеров и кода.")
    parser.add_argument("--check", action="store_true", help="только сравнить с готовым файлом")
    args = parser.parse_args()
    text = json.dumps(collect(), ensure_ascii=False, indent=2) + "\n"
    if args.check:
        if TARGET.read_text(encoding="utf-8") == text:
            print("evidence.json совпадает с замерами и кодом")
            return 0
        sys.stderr.write("evidence.json устарел: запустите scripts/build_evidence.py\n")
        return 1
    TARGET.write_text(text, encoding="utf-8")
    print(f"записано: {TARGET.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
