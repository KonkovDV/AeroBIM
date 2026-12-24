"""The sentences of a design brief against the model: real files in, findings out."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest
from customer_files import Item, check_package, docx_file, messages_of, model_file

from aerobim.application.services.clause_consistency import (
    ClauseConsistencyService,
    ElementsOfRun,
)
from aerobim.application.services.document_reading import PackageDocument
from aerobim.domain.clause_check import (
    RULE_CLAUSES_CHECKED,
    RULE_CLAUSES_NOT_CHECKED,
    DocumentClause,
)
from aerobim.domain.document_intake import RULE_DOCUMENT_PARTIAL, DocumentRole
from aerobim.domain.mark_tables import ElementKind
from aerobim.domain.model_elements import ModelElement
from aerobim.domain.models import (
    CapabilityState,
    RequirementSource,
    Severity,
    ValidationIssue,
    ValidationReport,
)
from aerobim.domain.requirement_clauses import read_clauses, requirement_of


def _wall(mark: str, width: float, **common: object) -> Item:
    properties = {"Pset_WallCommon": common} if common else None
    return Item("IfcWall", name=mark, mark=mark, width=width, properties=properties)


def _room(number: str, name: str, area: float, *, height: float = 0, zone: str = "") -> Item:
    quantities = {"NetFloorArea": area}
    if height:
        quantities["Height"] = height
    return Item(
        "IfcSpace",
        number,
        quantities={"Qto_SpaceBaseQuantities": quantities},
        attributes={"LongName": name},
        zone=zone or None,
    )


def _check(tmp_path: Path, items: Sequence[Item], *sentences: str) -> ValidationReport:
    return check_package(
        ifc=model_file(tmp_path / "Дом.ifc", items),
        technical_spec=docx_file(tmp_path / "ТЗ.docx", list(sentences)),
    )


def _findings(report: ValidationReport) -> list[ValidationIssue]:
    return [
        issue
        for issue in report.issues
        if issue.match_method == "clause" and issue.element_guid is not None
    ]


def _errors(report: ValidationReport) -> list[str]:
    return [issue.message for issue in _findings(report) if issue.severity is Severity.ERROR]


def _questions(report: ValidationReport) -> list[str]:
    return [issue.message for issue in _findings(report) if issue.severity is Severity.WARNING]


def test_every_kind_of_demand_finds_the_element_that_breaks_it(tmp_path: Path) -> None:
    items = [
        _wall("СТ-1", 200, LoadBearing=True, FireRating="REI 90"),
        _wall("СТ-2", 180, LoadBearing=True, FireRating="REI 45"),
        _wall("НС-1", 400, LoadBearing=False, IsExternal=True, ThermalTransmittance=0.5),
        _room("101", "Гостиная", 20.0, height=2800.0),
        _room("102", "Спальня", 16.8, height=2600.0),
        Item(
            "IfcDoor", "ДГ-1", "ДГ-1", attributes={"OverallWidth": 800.0, "OverallHeight": 2100.0}
        ),
        Item(
            "IfcSlab",
            "ПП-1",
            "ПП-1",
            material="Бетон B20",
            quantities={"Qto_SlabBaseQuantities": {"Width": 200.0}},
        ),
        Item("IfcColumn", "К-1", "К-1", properties={"Pset_ColumnCommon": {"FireRating": "R 60"}}),
    ]
    expected = {
        "Площадь жилых помещений должна быть не менее 18.5 м2.": (
            "Помещение 102 (Спальня): площадь 16,8 м², требуется не менее 18,5 м²."
        ),
        "Высота помещений — от 2,7 м": (
            "Помещение 102 (Спальня): высота 2,6 м, требуется не менее 2,7 м."
        ),
        "Толщина несущих стен не менее 200 мм": (
            "Стена СТ-2: толщина 180 мм, требуется не менее 200 мм."
        ),
        "Предел огнестойкости несущих стен — не менее REI 60": (
            "Стена СТ-2: предел огнестойкости REI 45, требуется не ниже REI 60."
        ),
        "Сопротивление теплопередаче наружных стен не менее 3,5 м²·°С/Вт": (
            "Стена НС-1: сопротивление теплопередаче 2 м²·°С/Вт, требуется не менее 3,5 м²·°С/Вт."
        ),
        "Ширина дверей не менее 900 мм": ("Дверь ДГ-1: ширина 800 мм, требуется не менее 900 мм."),
        "Плиты перекрытия толщиной 220 мм": (
            "Плита ПП-1: толщина 200 мм, в документе указано 220 мм."
        ),
        "Класс бетона плит не ниже B25": ("Плита ПП-1: класс бетона B20, требуется не ниже B25."),
        "Предел огнестойкости колонн — не менее R 90": (
            "Колонна К-1: предел огнестойкости R 60, требуется не ниже R 90."
        ),
    }

    report = _check(tmp_path, items, *expected)

    errors = _errors(report)
    assert len(errors) == len(expected)
    for number, (sentence, text) in enumerate(expected.items(), start=1):
        quote = sentence.rstrip(".")
        assert f"{text} Пункт документа «ТЗ.docx»: «{quote}» (абзац {number})." in errors
    assert report.summary.passed is False


def test_heat_loss_is_judged_from_above(tmp_path: Path) -> None:
    walls = [
        _wall("НС-1", 400, IsExternal=True, ThermalTransmittance=0.5),
        _wall("НС-2", 400, IsExternal=True, ThermalTransmittance=0.3),
    ]

    report = _check(
        tmp_path, walls, "Коэффициент теплопередачи наружных стен не более 0,31 Вт/(м²·°С)"
    )

    [error] = _errors(report)
    assert error.startswith(
        "Стена НС-1: коэффициент теплопередачи 0,5 Вт/(м²·°С), требуется не более 0,31 Вт/(м²·°С)."
    )


def test_width_of_the_frame_proves_only_a_violation_of_the_clear_width(tmp_path: Path) -> None:
    """Коробка уже нужного просвета: ошибка. Коробка шире: просвет всё равно неизвестен."""

    def door(mark: str, width: float) -> Item:
        return Item("IfcDoor", mark, mark, attributes={"OverallWidth": width})

    report = _check(
        tmp_path, [door("Д-1", 800.0), door("Д-2", 1000.0)], "Ширина дверей в свету не менее 900 мм"
    )

    [error] = _errors(report)
    assert "Дверь Д-1" in error
    assert "в свету" in error
    [gap] = [i.message for i in report.issues if i.rule_id == RULE_CLAUSES_NOT_CHECKED]
    assert "размера в свету нет (элементов 1 из 2: Д-2)" in gap
    assert report.summary.passed is False


def test_agreeing_model_passes_and_the_report_says_what_was_checked(tmp_path: Path) -> None:
    items = [
        _wall("СТ-1", 220, LoadBearing=True, FireRating="REI 120"),
        _room("101", "Гостиная", 20.0, height=2900.0),
    ]

    report = _check(
        tmp_path,
        items,
        "Несущие стены: толщина не менее 200 мм, предел огнестойкости не менее REI 60",
        "Площадь помещения 101 не менее 18 м²",
        "Высота помещений не менее 2,7 м",
    )

    assert _findings(report) == []
    assert messages_of(report, RULE_CLAUSES_NOT_CHECKED) == []
    [checked] = messages_of(report, RULE_CLAUSES_CHECKED)
    assert "«ТЗ.docx» сверен с моделью: требований 4, нарушено 0." in checked
    assert "«Высота помещений не менее 2,7 м» (абзац 3), высота: элементов 1" in checked
    assert report.summary.passed is True


def test_model_that_does_not_say_which_walls_carry_load_is_not_guessed(tmp_path: Path) -> None:
    thin = _check(tmp_path, [_wall("СТ-1", 120)], "Толщина несущих стен не менее 200 мм")
    thick = _check(tmp_path, [_wall("СТ-1", 250)], "Толщина несущих стен не менее 200 мм")

    assert _findings(thin) == []
    [note] = messages_of(thin, RULE_CLAUSES_NOT_CHECKED)
    assert "в модели не отмечено, несущие ли это (СТ-1), а толщина у них не подходит" in note
    assert thin.summary.passed is False
    # A wall that is thick enough anyway leaves nothing to ask, but proves nothing either.
    [note] = messages_of(thick, RULE_CLAUSES_NOT_CHECKED)
    assert "в модели нет таких элементов: несущие стены" in note
    assert thick.summary.passed is False


def test_partitions_and_finishes_are_not_the_walls_of_the_brief(tmp_path: Path) -> None:
    items = [
        _wall("СТ-1", 250),
        Item("IfcWall", "Перегородка_80", width=80.0),
        Item("IfcWall", "Отделка_Штукатурка_20", width=20.0),
        Item("IfcSlab", "Пол_Плитка_60", quantities={"Qto_SlabBaseQuantities": {"Width": 60.0}}),
        Item("IfcSlab", "ПП-1", quantities={"Qto_SlabBaseQuantities": {"Width": 200.0}}),
    ]

    report = _check(tmp_path, items, "Толщина стен не менее 200 мм", "Толщина плит 200 мм")
    partitions = _check(tmp_path, items, "Толщина перегородок не менее 100 мм")

    assert _findings(report) == []
    [checked] = messages_of(report, RULE_CLAUSES_CHECKED)
    assert "не отнесены отделка и перегородки: Перегородка_80, Отделка_Штукатурка_20" in checked
    assert report.summary.passed is True
    assert _errors(partitions)[0].startswith("Стена «Перегородка_80»: толщина 80 мм")


def test_same_room_number_on_two_floors_is_a_question(tmp_path: Path) -> None:
    sentence = "Помещение 101 должно иметь площадь не менее 18 м²"
    one_small = [_room("101", "Офис", 20.0), _room("101", "Склад", 12.0)]
    both_small = [_room("101", "Офис", 16.0), _room("101", "Склад", 12.0)]

    question = _check(tmp_path, one_small, sentence)
    broken = _check(tmp_path, both_small, sentence)

    assert _errors(question) == []
    assert "Помещений с этим номером в модели несколько" in _questions(question)[0]
    assert question.summary.passed is False
    assert len(_errors(broken)) == 2


def test_flat_with_a_loggia_is_a_question_only_when_the_loggia_decides(tmp_path: Path) -> None:
    rooms = [
        _room("1", "Спальня", 20.0, zone="Квартира 12"),
        _room("2", "Кухня", 15.0, zone="Квартира 12"),
        _room("3", "Лоджия", 4.0, zone="Квартира 12"),
    ]

    decides = _check(tmp_path, rooms, "Общая площадь квартиры 12 не менее 38 м²")
    enough = _check(tmp_path, rooms, "Общая площадь квартиры 12 не менее 35 м²")
    small = _check(tmp_path, rooms, "Общая площадь квартиры 12 не менее 50 м²")

    assert "Ещё 4 м² занимают балконы и лоджии" in _questions(decides)[0]
    assert _findings(enough) == [] and enough.summary.passed is True
    assert "Квартира 12: площадь 35 м², требуется не менее 50 м²" in _errors(small)[0]


def test_layered_wall_is_judged_by_its_masonry(tmp_path: Path) -> None:
    sentence = "Толщина стен не менее 200 мм"
    core = Item("IfcWall", "СТ-1", "СТ-1", layers=(20.0, 200.0, 100.0))
    sandwich = Item("IfcWall", "СТ-2", "СТ-2", layers=(80.0, 150.0, 80.0))
    thin = Item("IfcWall", "СТ-3", "СТ-3", layers=(10.0, 120.0))

    report = _check(tmp_path, [core, sandwich, thin], sentence)

    assert [message.split(":")[0] for message in _errors(report)] == ["Стена СТ-3"]
    [question] = _questions(report)
    assert question.startswith("Стена СТ-2: толщина 310 мм")
    assert "Стена состоит из слоёв 80 + 150 + 80 мм" in question


def test_missing_value_and_missing_elements_are_named(tmp_path: Path) -> None:
    items = [_wall("СТ-1", 200, FireRating="REI 60"), _wall("СТ-2", 200), _wall("СТ-3", 200)]

    report = _check(
        tmp_path,
        items,
        "Предел огнестойкости стен — REI 60",
        "Предел огнестойкости колонн — R 90",
        "Толщина стены СТ-7 — 300 мм",
    )

    assert _findings(report) == []
    [note] = messages_of(report, RULE_CLAUSES_NOT_CHECKED)
    assert "есть пункты, которые не удалось сверить: 3" in note
    assert "в модели не указан предел огнестойкости (элементов 2 из 3: СТ-2, СТ-3)" in note
    assert "в модели нет колонн" in note
    assert "в модели нет элемента с маркой СТ-7" in note
    assert report.summary.passed is False


def test_kitchen_is_no_living_room_and_kitchen_living_room_is_asked_about(tmp_path: Path) -> None:
    rooms = [
        _room("1", "Спальня", 19.0),
        _room("2", "Кухня", 9.0),
        _room("3", "Кухня-гостиная", 17.0),
        _room("4", "Санузел", 4.0),
    ]

    report = _check(tmp_path, rooms, "Площадь жилых помещений не менее 18 м²")

    assert _findings(report) == []
    [note] = messages_of(report, RULE_CLAUSES_NOT_CHECKED)
    assert "не отмечено, жилые ли это (3 (Кухня-гостиная))" in note


@pytest.mark.parametrize(
    ("required", "rating", "bearing", "errors", "questions"),
    [
        ("REI 60", "REI 90", True, 0, 0),
        ("REI 60", "REI60", True, 0, 0),
        ("REI 60", "REI 45", True, 1, 0),
        # R is set for walls that carry load. A partition needs no R.
        ("REI 60", "EI 60", False, 0, 0),
        ("REI 60", "EI 60", None, 0, 1),
        ("REI 60", "EI 60", True, 1, 0),
        ("REI 60", "EI 45", False, 1, 0),
    ],
)
def test_fire_rating_is_compared_by_meaning(
    tmp_path: Path, required: str, rating: str, bearing: bool | None, errors: int, questions: int
) -> None:
    common = {"FireRating": rating} | ({} if bearing is None else {"LoadBearing": bearing})

    report = _check(
        tmp_path, [_wall("СТ-1", 200, **common)], f"Предел огнестойкости стен {required}"
    )

    assert (len(_errors(report)), len(_questions(report))) == (errors, questions)


def test_stronger_concrete_than_a_bare_class_is_a_question(tmp_path: Path) -> None:
    column = Item("IfcColumn", "К-1", "К-1", material="Бетон В30")

    bare = _check(tmp_path, [column], "Класс бетона колонн B25")
    bound = _check(tmp_path, [column], "Класс бетона колонн не ниже B25")

    assert (
        _errors(bare) == [] and "класс бетона B30, в документе указано B25" in _questions(bare)[0]
    )
    assert _findings(bound) == [] and bound.summary.passed is True


def test_names_of_revit_and_of_the_moscow_property_sets_are_read(tmp_path: Path) -> None:
    items = [
        Item(
            "IfcWall",
            "Базовая стена:Монолит_180:345678",
            type_name="Базовая стена:Монолит_180",
            width=180.0,
            properties={"Прочее": {"Несущие конструкции": "Да", "Предел огнестойкости": "REI 45"}},
        ),
        Item("IfcSpace", "Гостиная", properties={"ExpCheck_Space": {"RUS_Height": 2500.0}}),
    ]

    report = _check(
        tmp_path,
        items,
        "Несущие стены: толщина не менее 200 мм, предел огнестойкости REI 90",
        "Высота помещений не менее 2,7 м",
    )

    errors = " ".join(_errors(report))
    assert "толщина 180 мм, требуется не менее 200 мм" in errors
    assert "предел огнестойкости REI 45, требуется не ниже REI 90" in errors
    assert "высота 2500 м" not in errors and "высота 2,5 м, требуется не менее 2,7 м" in errors


def test_many_equal_violations_are_one_finding(tmp_path: Path) -> None:
    walls = [_wall("СТ-1", 120) for _number in range(60)]
    different = [_wall(f"СТ-{number}", 100 + number) for number in range(1, 41)]

    same = _check(tmp_path, walls, "Толщина стен не менее 200 мм")
    many = _check(tmp_path, different, "Толщина стен не менее 200 мм")

    [finding] = _findings(same)
    assert "Таких элементов: 60." in finding.message
    assert len([ref for ref in finding.evidence_refs if ref.startswith("ifc:guid:")]) == 50
    assert len(_errors(many)) == 31
    assert "не отвечают пункту документа «ТЗ.docx», ещё 10" in _errors(many)[-1]


def test_sentence_with_a_word_the_program_does_not_know_is_named(tmp_path: Path) -> None:
    sentence = "Стены лестничных клеток — REI 150"

    walls = [_wall("СТ-1", 200, FireRating="REI 60")]
    report = _check(tmp_path, walls, sentence, "Толщина стен не менее 200 мм.")

    assert _findings(report) == []
    [partial] = messages_of(report, RULE_DOCUMENT_PARTIAL)
    assert f"программа их не поняла: 1. Это: «{sentence}» (абзац 1)." in partial
    assert report.summary.passed is False


def test_sentences_without_a_model_are_not_reported_as_checked(tmp_path: Path) -> None:
    document = docx_file(tmp_path / "ТЗ.docx", ["Толщина стен не менее 200 мм"])

    report = check_package(ifc=None, technical_spec=document)

    assert messages_of(report, RULE_CLAUSES_CHECKED) == []
    assert len(report.requirements) == 1
    assert report.summary.passed is False


def _document(sentence: str) -> PackageDocument:
    source = RequirementSource(text=sentence)
    [clause] = read_clauses(sentence).clauses
    requirement = requirement_of(clause, source, rule_id="R-1")
    return PackageDocument(
        role=DocumentRole.TECHNICAL_SPEC,
        source=source,
        clauses=(DocumentClause(clause, requirement, "ТЗ.docx"),),
    )


class _CountingReader:
    def __init__(self) -> None:
        self.asked: list[set[ElementKind]] = []

    def read(self, ifc_path: Path, kinds: object) -> tuple[ModelElement, ...]:
        self.asked.append(set(kinds))  # type: ignore[call-overload]
        return ()


def test_model_is_opened_once_for_all_checks_of_a_run() -> None:
    reader = _CountingReader()
    elements = ElementsOfRun(reader, also=[ElementKind.ROOM])

    elements.read(Path("m.ifc"), [ElementKind.WALL])
    elements.read(Path("m.ifc"), [ElementKind.ROOM, ElementKind.WALL])

    assert reader.asked == [{ElementKind.WALL, ElementKind.ROOM}]


class _BrokenReader:
    def read(self, ifc_path: Path, kinds: object) -> tuple[ModelElement, ...]:
        raise RuntimeError("LENGTHUNIT scale NOT_VERIFIED")


def test_unread_model_is_said_plainly_and_blocks_the_pass() -> None:
    service = ClauseConsistencyService(_BrokenReader())

    issues, capability = service.evaluate(
        ifc_path=Path("m.ifc"), documents=[_document("Толщина стен 200 мм")]
    )

    assert [issue.rule_id for issue in issues] == [RULE_CLAUSES_NOT_CHECKED]
    assert "не сверены с моделью: «ТЗ.docx»" in issues[0].message
    assert capability is not None and capability.status is CapabilityState.NOT_VERIFIED


def test_missing_reader_is_not_a_pass() -> None:
    issues, capability = ClauseConsistencyService(None).evaluate(
        ifc_path=Path("m.ifc"), documents=[_document("Толщина стен 200 мм")]
    )

    assert issues == ()
    assert capability is not None and capability.status is CapabilityState.NOT_VERIFIED
