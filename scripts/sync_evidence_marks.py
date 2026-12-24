#!/usr/bin/env python3
"""Числа в текстах берутся из evidence.json.

Метка состоит из двух комментариев вокруг числа, на GitHub их не видно:

    Верно названо <!--ev:planted_errors.first_run.named.share|0%-->64<!--/ev--> % ошибок.

Ключ записан как путь через точку. Формат после черты: «0» целое, «1» один знак после запятой,
«0%» и «1%» доля в процентах без знака «%». Без формата целое число или строка ставятся как есть.
В файлах *.en.md дробная часть отделяется точкой, в остальных запятой.

    python scripts/sync_evidence_marks.py --write    # вписать числа
    python scripts/sync_evidence_marks.py --check    # код 1 и список расхождений
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SKIP = {".git", ".venv", ".local", "node_modules", "artifacts", "var", "dist"}
MARK = re.compile(r"<!--ev:([\w.]+)(?:\\?\|([01]%?))?-->(.*?)<!--/ev-->")


class MarkError(ValueError):
    pass


def lookup(evidence: Any, key: str) -> Any:
    value = evidence
    for part in key.split("."):
        if not isinstance(value, dict) or part not in value:
            raise MarkError(f"в evidence.json нет ключа «{key}»")
        value = value[part]
    return value


def render(value: Any, form: str | None, *, point: str) -> str:
    if form is None:
        if isinstance(value, bool) or not isinstance(value, int | str):
            raise MarkError("дробному числу нужен формат: 0, 1, 0% или 1%")
        return str(value)
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise MarkError(f"формат {form} ждёт число")
    number = value * 100 if form.endswith("%") else value
    return f"{number:.{form[0]}f}".replace(".", point)


def fill(text: str, evidence: Any, *, point: str) -> tuple[str, list[str]]:
    """Текст с верными числами и список того, что расходилось."""

    wrong: list[str] = []

    def put(found: re.Match[str]) -> str:
        key, form, shown = found.groups()
        line = text.count("\n", 0, found.start()) + 1
        try:
            right = render(lookup(evidence, key), form, point=point)
        except MarkError as problem:
            raise MarkError(f"{line}: {problem}") from None
        if right != shown:
            wrong.append(f"{line}: {key}: в тексте «{shown}», верно «{right}»")
        return found.group(0).replace(f"-->{shown}<!--", f"-->{right}<!--")

    if text.count("<!--ev:") != len(MARK.findall(text)):
        raise MarkError("есть метка без закрывающего комментария или с неизвестным форматом")
    return MARK.sub(put, text), wrong


def documents(root: Path) -> Iterator[Path]:
    for path in sorted(root.rglob("*.md")):
        if not SKIP & set(path.relative_to(root).parts):
            yield path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Числа в текстах из evidence.json.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    parser.add_argument("--root", type=Path, default=ROOT, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    evidence = json.loads((args.root / "evidence.json").read_text(encoding="utf-8"))
    problems: list[str] = []
    marks = 0
    for path in documents(args.root):
        text = path.read_text(encoding="utf-8")
        name = path.relative_to(args.root).as_posix()
        try:
            new, wrong = fill(text, evidence, point="." if name.endswith(".en.md") else ",")
        except MarkError as problem:
            problems.append(f"{name}: {problem}")
            continue
        marks += text.count("<!--ev:")
        if args.check:
            problems += [f"{name}:{line}" for line in wrong]
        elif new != text:
            path.write_text(new, encoding="utf-8")
            print(f"обновлено: {name}")
    if problems:
        sys.stderr.write("Числа в текстах расходятся с замерами:\n" + "\n".join(problems) + "\n")
        return 1
    print(f"чисел из evidence.json в текстах: {marks}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
