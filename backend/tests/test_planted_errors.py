"""Испытание на подброшенных ошибках: короткий прогон и сверка опубликованного итога с правилами."""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from pathlib import Path

import pytest

from aerobim.domain.study_design import wilson_interval
from aerobim.tools import planted_errors
from aerobim.tools.planted_errors import CELLS, SETS, run_all, run_case, summarize

ROOT = Path(__file__).resolve().parents[2]
REPORT = json.loads((ROOT / planted_errors.REPORT_PATH).read_text(encoding="utf-8"))


SECTIONS = sorted({cell.wordings or cell.kind for cell in CELLS})
# По модели не видно, какие двери стоят на путях эвакуации: здесь отказ и есть верный ответ.
NOT_CHECKABLE = {"held_out": {"ширина двери 6"}, "working": set()}


@pytest.mark.parametrize("section", SECTIONS)
@pytest.mark.parametrize("name", SETS)
def test_every_wording_is_understood(name: str, section: str) -> None:
    """Каждая формулировка набора по разу, виды файлов чередуются."""

    cells = [i for i, cell in enumerate(CELLS) if (cell.wordings or cell.kind) == section]
    verdicts = [run_case(name, cells[number % len(cells)], number) for number in range(6)]

    missed = {verdict.wording for verdict in verdicts if not verdict.named}
    assert missed == {wording for wording in NOT_CHECKABLE[name] if wording.startswith(section)}
    assert all(verdict.refused for verdict in verdicts if not verdict.named)
    assert not any(verdict.false_alarms for verdict in verdicts)


def test_every_kind_of_error_is_named_in_every_kind_of_file() -> None:
    found = summarize(run_all("working", per_cell=1, workers=1))

    assert found["pairs"] == len(CELLS)
    assert found["missed"] == []
    assert found["false_alarms"] == []


def test_published_report_comes_from_the_frozen_wordings() -> None:
    wordings = (ROOT / planted_errors.WORDINGS_PATH).read_bytes()

    assert REPORT["wordings_sha256"] == hashlib.sha256(wordings).hexdigest()
    assert REPORT["customer_data"] is False
    assert set(REPORT["sets"]) == set(SETS)


def test_first_run_stays_beside_the_present_result() -> None:
    """Итог после разбора промахов завышен, без первого прогона его показывать нельзя."""

    first = json.loads((ROOT / planted_errors.FIRST_RUN_PATH).read_text(encoding="utf-8"))

    assert REPORT["held_out_first_run"] == first
    assert first["named"]["count"] < REPORT["sets"]["held_out"]["named"]["count"]


def test_published_shares_follow_from_the_counts() -> None:
    results = [*REPORT["sets"].values(), REPORT["held_out_first_run"]]
    for result in results:
        for key in ("named", "wordings_named", "silent", "passed_with_error", "false_alarm"):
            share = result[key]
            interval = wilson_interval(share["count"], share["of"])
            assert share["share"] == pytest.approx(share["count"] / share["of"], abs=1e-4)
            assert share["low"] == pytest.approx(interval.lower, abs=1e-4)
            assert share["high"] == pytest.approx(interval.upper, abs=1e-4)
    for result in REPORT["sets"].values():
        assert result["named"]["of"] - result["named"]["count"] == len(result["missed"])


def test_error_that_nobody_mentioned_is_counted_as_silent() -> None:
    """Судья испытания должен уметь сказать «пропустила», иначе ноль ничего не значит."""

    verdict = run_case("working", 0, 0)
    blind = replace(verdict, named=False, refused=False, outcome="pass")

    assert not verdict.silent
    assert blind.silent
    assert summarize([blind])["silent"]["count"] == 1
    assert summarize([blind])["passed_with_error"]["count"] == 1
