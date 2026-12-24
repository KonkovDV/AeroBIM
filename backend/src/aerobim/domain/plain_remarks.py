"""The finding of a check, said in one plain Russian sentence.

``issue.message`` stays the English record of the check: the store, the volume table
and the tests match it word for word. A person gets a sentence made of the fields of
the finding instead: what it is about, what was found and what is needed.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Final

from aerobim.domain.models import ComparisonOperator, FindingCategory, ValidationIssue
from aerobim.domain.plain_words import (
    ELEMENT,
    field_words,
    kind_words,
    plain_value,
    speaks_russian,
    unit_words,
)
from aerobim.domain.target_ref import is_unrestricted_target_ref

_Say = Callable[[ValidationIssue, "re.Match[str]"], str]

_SENTENCE_END: Final = re.compile(r"\.\s+")
_LAST_WORD: Final = re.compile(r"([^\W\d_]+)$")
# «п. 4.2», «стр. 3», «изм. 1»: a full stop here does not close the sentence.
_ABBREVIATIONS: Final = frozenset(
    (
        "п пп стр рис пом эт кв ул д корп г гг т тт табл л см изм разд ст черт поз мин макс "
        "шт тыс млн кол марк напр рев"
    ).split()
)

_MARKS_OF_ADVICE = re.compile(r"^(?:\[(?:ungrounded|advisory[\w -]*)\]\s*)+", re.IGNORECASE)
_SOURCES: Final[dict[str, str]] = {
    "structured-text": "в таблице требований",
    "inline-text": "в тексте требований",
    "technical-specification": "в техническом задании",
    "calculation": "в расчёте",
    "drawing": "на листе",
    "ids": "в файле IDS",
}
_FACETS: Final[dict[str, str]] = {
    "entity": "класс элемента",
    "attribute": "атрибут",
    "property": "свойство",
    "classification": "классификация",
    "material": "материал",
    "partof": "принадлежность",
}


def first_sentence(text: str) -> str:
    """The first sentence without its full stop, «см. п. 4.2 ТЗ» and file names kept whole."""

    stripped = text.strip()
    for end in _SENTENCE_END.finditer(stripped):
        head = stripped[: end.start()]
        if head.count("«") > head.count("»"):
            continue
        word = _LAST_WORD.search(head)
        if word is not None and word[1].casefold() in _ABBREVIATIONS:
            # «3 шт. Место в документе»: a piece count may close the sentence after all.
            if word[1] != "шт" or not stripped[end.end() :][:1].isupper():
                continue
        if head.isdigit():
            continue
        return head.rstrip(".")
    return stripped.rstrip(".")


def subject(issue: ValidationIssue) -> str:
    """«Стена СТ-1», «Стена «Наружная 380»» or just «Стена»."""

    noun = kind_words(issue.ifc_entity).one
    reference = _reference(issue)
    if reference:
        return f"{noun} {reference}"
    return f"{noun} «{issue.element_name}»" if issue.element_name else noun


def _reference(issue: ValidationIssue) -> str:
    text = (issue.target_ref or "").strip()
    if not text or is_unrestricted_target_ref(text) or text == (issue.element_guid or ""):
        return ""
    return text


def need(issue: ValidationIssue) -> str:
    """«требуется не менее 25 м²»."""

    if issue.operator is ComparisonOperator.EXISTS or issue.expected_value is None:
        return "значение должно быть указано"
    value = plain_value(issue.expected_value, issue.unit)
    if issue.operator is ComparisonOperator.GREATER_OR_EQUAL:
        return f"требуется не менее {value}"
    if issue.operator is ComparisonOperator.LESS_OR_EQUAL:
        return f"требуется не более {value}"
    return f"требуется {value}"


def _field(issue: ValidationIssue) -> str:
    return field_words(
        issue.property_name, property_set=issue.property_set, ifc_entity=issue.ifc_entity
    )


def _value_named(words: str) -> str:
    """After «значение»: «площадь», поля «Pset.Name», признака «наружная конструкция»."""

    for one, of in (("поле ", "поля "), ("признак ", "признака ")):
        if words.startswith(one):
            return of + words.removeprefix(one)
    return f"«{words}»"


def _found(issue: ValidationIssue) -> str:
    """«площадь 20 м²», «признак «наружная конструкция» — нет»."""

    value = plain_value(issue.observed_value, issue.unit)
    joint = " — " if value in {"да", "нет", "не указано"} else " "
    return f"{_field(issue)}{joint}{value}"


def _mismatch(issue: ValidationIssue, _match: re.Match[str]) -> str:
    return f"{subject(issue)}: {_found(issue)}, {need(issue)}"


def _absent(issue: ValidationIssue, whose: str) -> str:
    wanted = ""
    if issue.operator is not ComparisonOperator.EXISTS and issue.expected_value is not None:
        wanted = f", {need(issue)}"
    return f"{whose} в модели нет значения {_value_named(_field(issue))}{wanted}"


def _missing_everywhere(issue: ValidationIssue, _match: re.Match[str]) -> str:
    if _reference(issue):
        return _absent(issue, f"{subject(issue)}:")
    return _absent(issue, f"У всех {kind_words(issue.ifc_entity).many}")


def _missing_somewhere(issue: ValidationIssue, match: re.Match[str]) -> str:
    many = kind_words(issue.ifc_entity).many
    return _absent(issue, f"У {match['some']} из {match['all']} {many}")


def _no_elements(issue: ValidationIssue, match: re.Match[str]) -> str:
    words = kind_words(issue.ifc_entity)
    if _reference(issue):
        return f"{subject(issue)}: такого элемента в модели нет"
    many = words.many if words is not ELEMENT else f"элементов вида {match['entity']}"
    return f"В модели нет {many}, а правило проверяет именно их"


def _not_compared(issue: ValidationIssue, _match: re.Match[str]) -> str:
    return (
        f"{subject(issue)}: значение {_value_named(_field(issue))} не сверено, "
        "в модели не указаны единицы измерения"
    )


def _strange_unit(issue: ValidationIssue, _match: re.Match[str]) -> str:
    return (
        f"{subject(issue)}: значение {_value_named(_field(issue))} сверено без пересчёта, "
        f"единица «{unit_words(issue.unit)}» программе не знакома"
    )


def _quantity(issue: ValidationIssue, _match: re.Match[str]) -> str:
    stated = plain_value(issue.expected_value, issue.unit)
    held = plain_value(issue.observed_value, issue.unit)
    return f"{subject(issue)}: {_field(issue)} в документе {stated}, в модели {held}"


def _quantity_coverage(issue: ValidationIssue, match: re.Match[str]) -> str:
    many = kind_words(issue.ifc_entity).many
    stated = plain_value(issue.expected_value, issue.unit)
    return (
        f"У {match['some']} из {match['all']} {many} {_field(issue)} в модели "
        f"не совпадает с документом, где указано {stated}"
    )


def _quantity_missing(issue: ValidationIssue, _match: re.Match[str]) -> str:
    stated = plain_value(issue.expected_value, issue.unit)
    return f"{subject(issue)}: в документе {_field(issue)} {stated}, в модели значения нет"


def _drawing_mismatch(issue: ValidationIssue, _match: re.Match[str]) -> str:
    zone = issue.problem_zone
    sheet = f"на листе {zone.sheet_id} " if zone is not None and zone.sheet_id else "на листе "
    return f"{subject(issue)}: {sheet}{_found(issue)}, {need(issue)}"


def _drawing_missing(issue: ValidationIssue, _match: re.Match[str]) -> str:
    return f"{subject(issue)}: на листах нет значения {_value_named(_field(issue))}, {need(issue)}"


def _documents_differ(issue: ValidationIssue, match: re.Match[str]) -> str:
    first = _SOURCES.get(match["one"], "в одном документе")
    second = _SOURCES.get(match["two"], "в другом документе")
    left = plain_value(issue.expected_value, issue.unit)
    right = plain_value(issue.observed_value, issue.unit)
    if first == second:
        first, second = "в одном документе", "в другом"
    head = f"{subject(issue)}: " if _reference(issue) or issue.ifc_entity else ""
    return f"{head}{_field(issue)} {first} {left}, а {second} {right}"


def _not_numbers(issue: ValidationIssue, match: re.Match[str]) -> str:
    return (
        f"{subject(issue)}: {_field(issue)} в двух документах записано как «{match['a']}» "
        f"и «{match['b']}», сравнить их как числа не удалось"
    )


def _mapping(issue: ValidationIssue, _match: re.Match[str]) -> str:
    return (
        f"{subject(issue)}: значение {_value_named(_field(issue))} в двух документах относится "
        "к разным полям модели, "
        "совпадением это не считается"
    )


def _load(issue: ValidationIssue, match: re.Match[str]) -> str:
    unit = match["unit"]
    return (
        f"Нагрузка {match['id']}: в задании {plain_value(match['need'], unit)}, "
        f"в расчёте {plain_value(match['got'], unit)}"
    )


def _suppressed(issue: ValidationIssue, match: re.Match[str]) -> str:
    many = kind_words(issue.ifc_entity).many
    return f"Таких же расхождений у {many} ещё {match['n']}, по одному они не показаны"


def _ids(issue: ValidationIssue, match: re.Match[str]) -> str:
    expected = (issue.expected_value or "").strip()
    observed = (issue.observed_value or "").strip()
    whose = subject(issue)
    if expected:
        fact = f"факт {observed}" if observed else "значение отсутствует"
        return f"{whose}: {_field(issue)}: ожидалось {expected}, {fact}"
    facet = _FACETS.get((match["facet"] or "").strip().casefold(), "")
    tail = f" ({facet})" if facet else ""
    return f"{whose}: не выполнено требование IDS «{match['spec'].strip()}»{tail}"


def _section(issue: ValidationIssue, match: re.Match[str]) -> str:
    left = plain_value(issue.expected_value, issue.unit)
    right = plain_value(issue.observed_value, issue.unit)
    return f"{match['key']}: в проектной документации {left}, в рабочей {right}"


def _sheet_measure(issue: ValidationIssue, match: re.Match[str]) -> str:
    words = field_words(match["measure"], ifc_entity=issue.ifc_entity)
    return (
        f"{match['target']}: значение {_value_named(words)} на разных листах разное: "
        f"{match['shown']}"
    )


def _space_package(_issue: ValidationIssue, match: re.Match[str]) -> str:
    area = plain_value(match["area"], "m2")
    return (
        f"Для планировщика: помещений {match['all']}, с площадью {match['some']}, "
        f"вместе {area}, удачна ли планировка, программа не оценивает"
    )


def _space(_issue: ValidationIssue, match: re.Match[str]) -> str:
    area = match["area"]
    size = f", {plain_value(area, 'm2')}" if area != "unknown" else ", площадь не указана"
    return f"Для планировщика: помещение {match['label']}{size}"


def _say(template: str) -> _Say:
    def sentence(_issue: ValidationIssue, match: re.Match[str]) -> str:
        return template.format_map(match.groupdict())

    return sentence


# The first pattern that fits wins.
_SENTENCES: Final[tuple[tuple[re.Pattern[str], _Say], ...]] = tuple(
    (re.compile(pattern, re.DOTALL), sentence)
    for pattern, sentence in (
        (r"^\[IDS\] (?P<spec>.+?): FILE_SCHEMA .+? is a pre-final", _say(
            "Требование IDS «{spec}» проверено на предварительной версии IFC4x3, "
            "модель стоит выгрузить заново"
        )),
        (r"^\[IDS\] (?P<spec>.+?): (?:IfcTester reported a version|FILE_SCHEMA )", _say(
            "Требование IDS «{spec}» не проверено: версия IFC модели ему не подходит"
        )),
        (r"^\[IDS\] (?P<spec>.+?): specification (?:status|was SKIPPED)", _say(
            "Требование IDS «{spec}» не проверено: проверка его пропустила"
        )),
        (r"^\[IDS\] (?P<spec>.+?): (?P<facet>[A-Za-z]*)", _ids),
        (r"does not match the expected value", _mismatch),
        (r"was not found on any", _missing_everywhere),
        (r"is missing on (?P<some>\d+) of (?P<all>\d+)", _missing_somewhere),
        (r"^No elements found for entity (?P<entity>\S+)", _no_elements),
        (r"could not be compared because IFC unit", _not_compared),
        (r"unit not recognized; raw comparison", _strange_unit),
        (r"^Incomplete IFC rule", lambda issue, _: (
            f"Правило {issue.rule_id} заполнено не до конца, проверка по нему не выполнена"
        )),
        (r"^(?P<n>\d+) further GlobalIds?|^(?P<m>\d+) further duplicated GlobalIds", lambda _, m: (
            f"Повторяющихся номеров элементов ещё {m['n'] or m['m']}, они не показаны"
        )),
        (r"^(?P<n>\d+) further \S+ property mismatches", _suppressed),
        (r"^Quantity mismatch for .+ on (?P<some>\d+) of (?P<all>\d+)", _quantity_coverage),
        (r"^Quantity mismatch for", _quantity),
        (r"^Declared quantity .+ not found", _quantity_missing),
        (r"^Drawing annotation does not match", _drawing_mismatch),
        (r"^No drawing annotations matched", _drawing_missing),
        (
            r"^Cross-document contradiction: .+\(from (?P<one>[\w-]+)\) but .+"
            r"\(from (?P<two>[\w-]+)\)",
            _documents_differ,
        ),
        (
            r"^Unparsed numeric token .*?'(?P<a>[^']*)' \(from [\w-]+\) vs "
            r"'(?P<b>[^']*)' \(from",
            _not_numbers,
        ),
        (r"^Unresolved cross-document alignment", _mapping),
        (
            r"^Load match failed for (?P<id>.+?): expected=(?P<need>\S+) "
            r"observed=(?P<got>\S+) ?(?P<unit>\S*)",
            _load,
        ),
        (r"^Load сверка matched", _say("Нагрузки в задании и расчёте совпали")),
        (r"^Load row (?P<id>\S+) missing", _say("Нагрузка {id}: в строке не хватает чисел")),
        (r"^loads\[(?P<n>\d+)\]", _say("Строка нагрузок {n} записана неверно")),
        (r"^PD/RD section value mismatch for (?P<key>[^:]+):", _section),
        (r"^PD/RD section metadata mismatch for (?P<key>[^:]+):", _section),
        (r"^Required PD value (?P<key>\S+) is missing", _say(
            "{key}: значение есть в проектной документации, но не в рабочей"
        )),
        (r"^Unresolved PD/RD section key (?P<key>\S+)", _say(
            "{key}: такого показателя нет в списке, его должен разобрать эксперт"
        )),
        (r"^Declared PD section (?P<code>\S+) has no matching RD", _say(
            "К разделу проектной документации {code} нет раздела рабочей"
        )),
        (r"^Measure (?P<measure>.+?) of (?P<target>.+?) differs across sheets: "
         r"(?P<shown>.+?)\. Neither", _sheet_measure),
        (r"^Detail (?P<id>.+?) is cited on (?P<sheets>.+?) and no sheet", _say(
            "Лист с узлом {id} не найден, а ссылка на него есть: {sheets}"
        )),
        (r"^Stamp field (?P<code>.+?) differs across sheets: (?P<shown>.+?)\. Unsigned", _say(
            "Поле штампа «{code}» на листах разное: {shown}"
        )),
        (r"^Sheet number (?P<n>.+?) is printed on (?P<sheets>.+?)\. Unsigned", _say(
            "Номер листа {n} стоит на нескольких листах: {sheets}"
        )),
        (r"^Sheet (?P<id>.+?) stamp name (?P<a>.+?) and body title (?P<b>.+?) differ", _say(
            "Лист {id}: в штампе название {a}, а на самом листе {b}"
        )),
        (r"^Stamps on (?P<n>\d+) sheets have neither", _say(
            "Штампов без шифра и номера изменения: {n}, ревизии комплекта не различить"
        )),
        (r"^Drawing region on (?:[Лл][Ии][Сс][Тт]\s+)?(?P<sheet>.*?) requires expert review", _say(
            "Лист {sheet}: графику чертежа программа не проверяет, её должен посмотреть эксперт"
        )),
        (r"^Layout priors on (?:[Лл][Ии][Сс][Тт]\s+)?(?P<sheet>.*?): ", _say(
            "Лист {sheet}: разметка на зоны предварительная, это не измерения"
        )),
        (r"^Drawing source (?P<label>.+?) lacks sheet_id", _say(
            "У листа {label} нет обозначения, его труднее связать с моделью"
        )),
        (r"^Annotation sheet_id (?P<sheet>.+?) not found", _say(
            "Лист {sheet} упомянут в данных, но среди загруженных чертежей его нет"
        )),
        (r"^(?P<n>\d+) drawing source\(s\) lack sheet_id", _say(
            "Листов без обозначения: {n}, место замечания на них показать труднее"
        )),
        (r"^Candidate space-efficiency observation.*NetFloorArea: (?P<some>\d+)/(?P<all>\d+); "
         r"sum≈(?P<area>[\d.]+?)\.? Name", _space_package),
        (r"^Candidate space-efficiency observation", _say(
            "Для планировщика: у помещений модели не указана площадь"
        )),
        (r"^Candidate observation for space '(?P<label>.*?)' \(.*?NetFloorArea=(?P<area>[\w.]+)",
         _space),
        (r"^Duplicate IFC GlobalId (?P<guid>\S+) occurs (?P<n>\d+) times", _say(
            "Номер элемента {guid} в модели повторяется, всего таких элементов {n}"
        )),
        (r"^GlobalId (?P<guid>\S+) is used by (?P<n>\d+)", _say(
            "Номер элемента {guid} в модели повторяется, всего таких элементов {n}"
        )),
        (r"^Invalid IFC GlobalId on (?P<kind>\S+): (?P<guid>.+)", _say(
            "У элемента неверный номер GlobalId: {guid}"
        )),
        (r"^FILE_SCHEMA \S+ is a pre-final", _say(
            "Модель сохранена в предварительной версии IFC4x3, её стоит выгрузить заново "
            "в IFC4X3_ADD2"
        )),
        (r"^Unsupported or unrecognized IFC FILE_SCHEMA (?P<token>\S+);", _say(
            "Версия модели {token} программе не знакома, нужна IFC2X3, IFC4 или IFC4X3"
        )),
        (r"^IFC file not found", _say("Файл модели не найден")),
        (r"^IFC SPF pre-gate failed: missing FILE_SCHEMA", _say(
            "В файле модели не указана версия IFC"
        )),
        (r"^IFC SPF pre-gate failed|^Unable to read IFC", _say(
            "Файл модели повреждён или это не IFC"
        )),
        (r"^Clash detection capability skipped: IfcClash unavailable", _say(
            "Пересечения элементов не проверялись: на этом компьютере не установлен модуль IfcClash"
        )),
        (r"^Clash detection required but ifc_path|^IDS validation requested but ifc_path", _say(
            "Проверка не выполнена: в комплекте нет модели"
        )),
        (r"^Clash detection (?:required|capability)", _say("Пересечения элементов не проверялись")),
        (r"^Spatial predicate hard_clash: elements (?P<a>\S+) / (?P<b>\S+)", _say(
            "Два элемента модели пересекаются: {a} и {b}"
        )),
        (r"^Spatial predicate clearance: elements (?P<a>\S+) / (?P<b>\S+)", _say(
            "Между элементами модели мало места: {a} и {b}"
        )),
        (r"^Spatial predicate \w+: elements (?P<a>\S+) / (?P<b>\S+)", _say(
            "Элементы модели мешают друг другу: {a} и {b}"
        )),
        (r"ezdxf optional extra not installed", _say(
            "Файл DXF не прочитан: на этом компьютере не установлен модуль чтения DXF"
        )),
        (r"^Document (?P<id>\S+) is present in current package only", _say(
            "В новой версии комплекта появился документ {id}"
        )),
        (r"^Document (?P<id>\S+) is present in previous package only", _say(
            "В новой версии комплекта нет документа {id}"
        )),
        (r"^Document type mismatch for (?P<id>.+?):", _say("У документа {id} сменился вид")),
        (r"^Stage mismatch for (?P<id>.+?):", _say("У документа {id} сменилась стадия")),
        (r"^Revision mismatch for (?P<id>.+?):", _say("У документа {id} сменилась ревизия")),
        (r"package lists source_id (?P<id>.+?) more than once", _say(
            "Документ {id} указан в составе комплекта дважды"
        )),
        (r"^IDS document (?:not found|has no root|is not well-formed|root element)", _say(
            "Файл IDS не прочитан: он повреждён, пуст или это не IDS"
        )),
        (r"^Unable to read IDS", _say("Файл IDS не прочитан")),
        (r"^Unsupported IDS facet '(?P<tag>.+?)'", _say(
            "Требование IDS с условием «{tag}» программа проверить не умеет"
        )),
        (r"^Mandatory PD section (?P<code>\S+) \((?P<label>.+?)\) is missing", _say(
            "В составе комплекта нет обязательного раздела {code} ({label})"
        )),
        (r"^PD section (?P<code>\S+) \((?P<label>.+?)\) has no paired RD", _say(
            "К разделу {code} ({label}) нет рабочей документации"
        )),
        (r"^Artifact (?P<id>\S+) declares format (?P<fmt>\S+);", _say(
            "Файл {id}: формат {fmt} программа не читает, сохраните его в IFC, PDF или DXF"
        )),
        (r"^Artifact (?P<id>\S+) declares unrecognized format (?P<fmt>[^;]+);", _say(
            "Файл {id}: формат {fmt} не распознан"
        )),
        (r"^Artifact (?P<id>\S+) lacks sheet cipher", _say("У файла {id} не указан шифр")),
        (r"^Artifact (?P<id>\S+) cipher (?P<code>\S+)", _say(
            "Шифр {code} файла {id} не соответствует разделу"
        )),
        (r"; replacement (?P<new>.+?) \(Rosstandart|is superseded(?: on \S+)? by (?P<newer>[^;]+);",
         lambda issue, m: (
             f"Указан отменённый документ {issue.observed_value or ''}".rstrip()
             + f", действует {m['new'] or m['newer']}"
         )),
        (r"^System pair (?P<a>\S+)↔(?P<b>\S+) has no matrix", _say(
            "Для систем {a} и {b} в таблице отступов нет строки, пара не проверена"
        )),
        (r"^Matrix-forbidden pair (?P<a>\S+)↔(?P<b>\S+)", _say(
            "Системы {a} и {b} по таблице отступов не должны пересекаться"
        )),
        (r"^OpenRebar asks for review by the responsible engineer", _say(
            "Отчёт об армировании должен проверить ответственный инженер"
        )),
        (r"^Office declared table has (?P<n>\d+)", _say(
            "Из таблицы расчёта прочитано строк: {n}, сам расчёт программа не проверяет"
        )),
    )
)  # fmt: skip

_BY_RULE: Final[dict[str, str]] = {
    "AEROBIM-IDS-CAPABILITY": "Требования IDS не проверялись: эта проверка не включена",
    "AEROBIM-IDS-AUDIT-CAPABILITY": "Файл IDS не проверен: эта проверка не включена",
    "AEROBIM-IDS-ERROR": "Требования IDS не проверены из-за ошибки программы",
    "AEROBIM-IDS-XSD-CAPABILITY": (
        "Файл IDS проверен не полностью: на этом компьютере нет официальной схемы IDS"
    ),
    "AEROBIM-IDS-XSD-INVALID": "Файл IDS не соответствует официальной схеме IDS",
    "AEROBIM-IDS-EMPTY-APPLICABILITY": (
        "В файле IDS есть требование, в котором не сказано, к чему оно относится"
    ),
    "AEROBIM-BSI-VALIDATION": "Внешняя проверка модели не выполнена",
    "AEROBIM-CUSTOMER-INTAKE": "Комплект не принят по правилам приёмки заказчика",
    "AEROBIM-QTY-ERROR": "Объёмы и площади не сверены из-за ошибки программы",
    "AEROBIM-LOAD-ERROR": "Нагрузки не сверены из-за ошибки программы",
    "AEROBIM-LOAD-FORMAT": (
        "Нагрузки не сверены: в файле расчёта нет строк вида «LOAD|номер|название|…»"
    ),
    "AEROBIM-LOAD-SCHEMA": "Нагрузки не сверены: в файле расчёта нет списка нагрузок",
    "AEROBIM-LOAD-JSON": "Нагрузки не сверены: файл расчёта повреждён",
    "AEROBIM-LIRA-NATIVE": ("Файл ЛИРА не прочитан: сохраните таблицу расчёта в Excel или Word"),
    "AEROBIM-LIRA-PDF": "Таблицу расчёта из PDF лучше приложить в Excel или Word",
    "AEROBIM-LIRA-OFFICE": "Таблица расчёта прочитана, сам расчёт программа не проверяет",
    "AEROBIM-UNIT-SCALE": (
        "В модели не удалось определить единицы измерения, числа с пересчётом не сверялись"
    ),
    "AEROBIM-LOGIC-SPARSE-PACKAGE": (
        "В комплекте нет требований: ни таблицы правил, ни файла IDS, ни технического задания"
    ),
    "AEROBIM-LOGIC-CALC-WITHOUT-REQ": (
        "Расчёт приложен без таблицы требований, его сверка с моделью только справочная"
    ),
    "AEROBIM-LOGIC-PD-WITHOUT-RD": "Приложена проектная документация без рабочей",
    "AEROBIM-LOGIC-RD-WITHOUT-PD": "Приложена рабочая документация без проектной",
    "AEROBIM-LOGIC-NATIVE-DWG-DECLARED": (
        "В комплекте указан файл DWG: программа его не читает, сохраните чертёж в PDF или DXF"
    ),
    "AEROBIM-CAD-INGEST": "Чертежи CAD не прочитаны: чтение таких файлов не включено",
    "AEROBIM-CAD-DXF": "Файл DXF не прочитан: он повреждён или записан с ошибкой",
    "AEROBIM-CAD-DWG": "Файл DWG программа не читает, сохраните чертёж в PDF или DXF",
    "AEROBIM-CAD-DWG-IMPOSSIBLE-SUPPORTED": (
        "Файл DWG программа не читает, сохраните чертёж в PDF или DXF"
    ),
    "AEROBIM-CAD-DWG-DERIVED": "Проверен файл, полученный из DWG, а не сам DWG",
    "AEROBIM-CAD-DWG-QA": "При переводе DWG в другой формат часть чертежа потеряна",
    "AEROBIM-CAD-RVT-NWD": "Файл Revit или Navisworks программа не читает, сохраните модель в IFC",
    "AEROBIM-CAD-RVT-NWD-IMPOSSIBLE-SUPPORTED": (
        "Файл Revit или Navisworks программа не читает, сохраните модель в IFC"
    ),
    "AEROBIM-REVISION-HASH": (
        "Один документ одной ревизии пришёл с разным содержимым, выберите верный"
    ),
    "AEROBIM-REVISION-MERGE": "Сравниваются разные ревизии одного документа",
    "AEROBIM-PACKAGE-DOC-IDENTITY-MISSING": "В составе комплекта есть документ без обозначения",
    "AEROBIM-PACKAGE-INVENTORY-MISSING": "Нет файла с составом комплекта, полнота не проверена",
    "AEROBIM-PACKAGE-INVENTORY-UNREADABLE": "Файл с составом комплекта не прочитан",
    "AEROBIM-PACKAGE-INVENTORY-SCHEMA": "Файл с составом комплекта записан в незнакомом виде",
    "AEROBIM-PACKAGE-KR-NOT-KZH": (
        "Раздел КР есть, а обязательного раздела КЖ нет: один другой не заменяет"
    ),
    "AEROBIM-PACKAGE-MISSING-SPECIFICATION": "В составе комплекта нет спецификации",
    "AEROBIM-PACKAGE-MISSING-SCHEDULE": "В составе комплекта нет ведомости",
    "AEROBIM-PACKAGE-SECTION-TITLE-ONLY": "Раздел указан только названием, содержания нет",
    "AEROBIM-PACKAGE-TECHNICAL-SPEC-MISSING-TOPIC": (
        "В техническом задании не раскрыта обязательная тема"
    ),
    "AEROBIM-PACKAGE-UNJUSTIFIED-CALCULATION": "В расчёте есть значение без обоснования",
    "AEROBIM-SIGNATURE-MISSING": "Нет файла подписи, который нужен для этого комплекта",
    "AEROBIM-SIGNATURE-AUDIT": "Файл подписи не прошёл проверку",
    "AEROBIM-NORM-PACK": "Набор правил по нормам не загружен",
    "AEROBIM-DETERMINISM-DIVERGENCE": (
        "Подсказка ИИ не совпала с точной проверкой, в итог вошла точная проверка"
    ),
    "AEROBIM-MEP-MATRIX-MISSING": "Нет таблицы отступов между инженерными системами",
    "AEROBIM-MEP-MATRIX-ERROR": "Таблица отступов между инженерными системами не обработана",
    "AEROBIM-MEP-FINDING": "Инженерные системы: пару должен посмотреть эксперт",
    "AEROBIM-MEP-FORBIDDEN": "Инженерные системы пересекаются там, где это запрещено",
    "AEROBIM-MEP-TEMPLATE": "Инженерные системы сверены с учебной таблицей отступов",
    "AEROBIM-MEP-UNCLASSIFIED": "Инженерные системы: пару программа оценить не смогла",
    "AEROBIM-AGR-IFC-SCHEMA": "Для передачи модели в АГР Москвы нужна версия IFC4",
    "AEROBIM-AGR-REFERENCE-VIEW": "Для передачи модели в АГР Москвы нужен вид ReferenceView",
    "AEROBIM-AGR-PROXY-BANNED": "В модели для АГР Москвы есть элемент без типа, это запрещено",
    "AEROBIM-AGR-FILE-SIZE": "Файл модели больше 500 МБ, АГР Москвы такой не примет",
    "AEROBIM-AGR-FILENAME": "Имя файла не соответствует правилам АГР Москвы",
    "AEROBIM-AGR-TEP-XML": "К модели для АГР Москвы нет исправного файла показателей (ТЭП)",
    "AEROBIM-AGR-TEP-ROOT": "Файл показателей (ТЭП) не похож на официальный образец",
    "AEROBIM-AGR-VEDOMOST-XSD": "Ведомость для АГР Москвы не прошла проверку по схеме",
    "AEROBIM-EGRZ-XML-MISSING": "Нет файла XML для экспертизы",
    "AEROBIM-EGRZ-XML-WELLFORMED": "Файл XML для экспертизы повреждён",
    "AEROBIM-EGRZ-XML-ROOT": "Файл XML для экспертизы другого вида, чем нужен",
    "AEROBIM-EGRZ-XML-XSD": "Файл XML для экспертизы не прошёл проверку по схеме Минстроя",
    "AEROBIM-EGRZ-XML-SCHEMA-STALE": "Схема Минстроя, по которой идёт проверка, устарела",
    "AEROBIM-EGRZ-XML-PARSER-BLOCKED": "Схему Минстроя не удалось загрузить, файл не проверен",
    "AEROBIM-AGENT-CAP": "Подсказки составлены не полностью: достигнут предел шагов",
    "AEROBIM-AGENT-NORM-HIT": "Найден похожий пункт нормы, его должен подтвердить эксперт",
    "AEROBIM-AGENT-NORMS": "Подсказки по нормам не получены",
    "AEROBIM-AGENT-IDS-DRAFT": "Составлен черновик требований IDS, его должен проверить эксперт",
    "AEROBIM-AGENT-IDS": "Черновик требований IDS не составлен",
    "AEROBIM-AGENT-LOAD": "Подсказки по нагрузкам не получены",
    "AEROBIM-AGENT-LOGIC": "Подсказки по составу комплекта не получены",
    "AEROBIM-AGENT-QTY": "Подсказки по объёмам не получены",
    "AEROBIM-AGENT-QTY-NO-IFC": "Подсказок по объёмам нет: в комплекте нет модели",
    "AEROBIM-AGENT-QTY-EMPTY": "Подсказок по объёмам нет: в документах не заявлено значений",
    "AEROBIM-AGENT-CLASH": "Подсказки по пересечениям не получены",
    "AEROBIM-AGENT-CLASH-NO-IFC": "Подсказок по пересечениям нет: в комплекте нет модели",
    "AEROBIM-AGENT-CLASH-HIT": "Два элемента, возможно, пересекаются, проверьте их в модели",
    "AEROBIM-AGENT-CLASH-NONE": "Пробная проверка пересечений ничего не нашла",
    "AEROBIM-AGENT-IFC-KG": "Для подсказок найдены связанные элементы модели",
    "AEROBIM-AGENT-IFC-KG-NO-IFC": "Связанные элементы не найдены: в комплекте нет модели",
    "AEROBIM-AGENT-MEP-CLASH": "Подсказки по инженерным системам не получены",
    "AEROBIM-AGENT-MEP-CLASH-NO-IFC": (
        "Подсказок по инженерным системам нет: в комплекте нет модели"
    ),
    "AEROBIM-AGENT-MEP-CLASH-HIT": "Инженерные системы, возможно, пересекаются",
    "AEROBIM-AGENT-MEP-CLASH-NONE": "Пробная проверка инженерных систем ничего не нашла",
    "AEROBIM-INTERPRET-IDS-DRAFT": (
        "Составлен черновик требований IDS, его должен проверить эксперт"
    ),
    "OPENREBAR-CONTRACT": "Отчёт об армировании записан в незнакомом виде",
    "OPENREBAR-PARTIAL-RESULT": "Отчёт об армировании неполный, плита могла попасть не вся",
    "OPENREBAR-OPT-FALLBACK": (
        "Раскрой арматуры посчитан запасным способом, отходы могут отличаться"
    ),
    "OPENREBAR-OPT-STRATEGY": "Раскрой арматуры посчитан не тем способом, который ожидался",
    "OPENREBAR-PROVENANCE-REFERENCE-MISSING": (
        "Не с чем сверить отчёт об армировании, его давность не проверена"
    ),
    "OPENREBAR-PROVENANCE-DIGEST": "Отчёт об армировании сделан по другой версии исходных данных",
    "OPENREBAR-PROJECT-CODE": "Отчёт об армировании относится к другому проекту",
    "OPENREBAR-WASTE-METRIC-MISSING": "В отчёте об армировании нет доли отходов",
    "OPENREBAR-WASTE-THRESHOLD": "Отходы арматуры больше заданного предела",
}

# What an English record adds after the finding, and a remark must not lose.
_RESERVATIONS: Final[tuple[tuple[str, str], ...]] = (
    ("unsigned pack", "Набор правил не подписан заказчиком, это не вывод о нарушении нормы."),
    ("Unsigned title-block reading", "Штамп прочитан программой, итог комплекта он не меняет."),
    ("Neither reading is the required", "Какое значение верное, программа не решает."),
    ("not proof the detail is absent", "Это не доказывает, что узла нет в подписанном комплекте."),
    ("not a verified geometric clash", "Пересечение по геометрии не проверено."),
    ("not correctness", "Это сравнение чисел, а не проверка расчёта."),
    ("OCR coincidence", "Совпадение в распознанном тексте ошибку не снимает."),
)


def plain_essence(issue: ValidationIssue) -> str | None:
    """One Russian sentence for an English record, ``None`` when there is none to say."""

    text = _MARKS_OF_ADVICE.sub("", issue.message.strip())
    if not text or speaks_russian(text):
        return None
    for pattern, sentence in _SENTENCES:
        match = pattern.search(text)
        if match is not None:
            return sentence(issue, match)
    return _BY_RULE.get(issue.rule_id.removeprefix("AGENT-"))


def plain_facts(issue: ValidationIssue) -> str:
    """The exact field of the model and the reservations of the record."""

    parts: list[str] = []
    if issue.property_name and issue.category is not FindingCategory.CROSS_DOCUMENT:
        name = issue.property_name
        exact = f"{issue.property_set}.{name}" if issue.property_set else name
        held = plain_value(issue.observed_value, issue.unit)
        parts.append(f"Поле {exact}: {held}, {need(issue)}.")
    parts.extend(said for mark, said in _RESERVATIONS if mark in issue.message)
    return " ".join(parts)


__all__ = ["first_sentence", "need", "plain_essence", "plain_facts", "subject"]
