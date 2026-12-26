"""Russian words for what a model calls IfcWall, NetFloorArea and kN/m2.

A reader of the report is an engineer or a customer, not a programmer. The exact
name of the field stays in the details of a remark, next to these words.
"""

from __future__ import annotations

import re
from typing import Final, NamedTuple

from aerobim.domain.quantity import normalize_unit_token


class KindWords(NamedTuple):
    one: str
    """«Стена»: opens a sentence."""
    many: str
    """«стен»: stands after «из 12», «у всех» and «нет»."""


ELEMENT: Final = KindWords("Элемент", "элементов")

_KINDS: Final[dict[str, KindWords]] = {
    "WALL": KindWords("Стена", "стен"),
    "CURTAINWALL": KindWords("Витраж", "витражей"),
    "SLAB": KindWords("Плита", "плит"),
    "ROOF": KindWords("Кровля", "кровель"),
    "SPACE": KindWords("Помещение", "помещений"),
    "ZONE": KindWords("Зона", "зон"),
    "BUILDINGSTOREY": KindWords("Этаж", "этажей"),
    "BUILDING": KindWords("Здание", "зданий"),
    "SITE": KindWords("Участок", "участков"),
    "PROJECT": KindWords("Проект", "проектов"),
    "DOOR": KindWords("Дверь", "дверей"),
    "WINDOW": KindWords("Окно", "окон"),
    "COLUMN": KindWords("Колонна", "колонн"),
    "BEAM": KindWords("Балка", "балок"),
    "MEMBER": KindWords("Элемент каркаса", "элементов каркаса"),
    "PLATE": KindWords("Пластина", "пластин"),
    "STAIR": KindWords("Лестница", "лестниц"),
    "STAIRFLIGHT": KindWords("Лестничный марш", "лестничных маршей"),
    "RAMP": KindWords("Пандус", "пандусов"),
    "RAILING": KindWords("Ограждение", "ограждений"),
    "COVERING": KindWords("Слой отделки", "слоёв отделки"),
    "FOOTING": KindWords("Фундамент", "фундаментов"),
    "PILE": KindWords("Свая", "свай"),
    "REINFORCINGBAR": KindWords("Арматурный стержень", "арматурных стержней"),
    "REINFORCINGMESH": KindWords("Арматурная сетка", "арматурных сеток"),
    "OPENINGELEMENT": KindWords("Проём", "проёмов"),
    "FURNISHINGELEMENT": KindWords("Предмет мебели", "предметов мебели"),
    "FURNITURE": KindWords("Предмет мебели", "предметов мебели"),
    "PIPESEGMENT": KindWords("Труба", "труб"),
    "DUCTSEGMENT": KindWords("Воздуховод", "воздуховодов"),
    "CABLECARRIERSEGMENT": KindWords("Кабельный лоток", "кабельных лотков"),
    "FLOWSEGMENT": KindWords("Участок сети", "участков сети"),
    "FLOWTERMINAL": KindWords("Прибор", "приборов"),
    "SYSTEM": KindWords("Инженерная система", "инженерных систем"),
    "MATERIAL": KindWords("Материал", "материалов"),
    "BUILDINGELEMENTPROXY": KindWords("Элемент без типа", "элементов без типа"),
}

_FIELDS: Final[dict[str, str]] = {
    "netfloorarea": "площадь",
    "grossfloorarea": "общая площадь",
    "netarea": "площадь",
    "grossarea": "общая площадь",
    "area": "площадь",
    "netsidearea": "площадь поверхности без проёмов",
    "grosssidearea": "площадь поверхности",
    "netvolume": "объём без проёмов",
    "grossvolume": "объём",
    "volume": "объём",
    "netweight": "масса",
    "grossweight": "масса",
    "thickness": "толщина",
    "nominalthickness": "толщина",
    "depth": "глубина",
    "height": "высота",
    "overallheight": "высота",
    "overallwidth": "ширина",
    "finishceilingheight": "высота до потолка",
    "length": "длина",
    "perimeter": "периметр",
    "diameter": "диаметр",
    "bardiameter": "диаметр арматуры",
    "span": "пролёт",
    "execution": "исполнение",
    "count": "количество",
    "quantity": "количество",
    "load": "нагрузка",
    "firerating": "предел огнестойкости",
    "loadbearing": "признак «несущая конструкция»",
    "isexternal": "признак «наружная конструкция»",
    "combustible": "признак «горючий материал»",
    "combustibilityclass": "класс горючести",
    "thermaltransmittance": "коэффициент теплопередачи",
    "thermalconductivity": "теплопроводность",
    "acousticrating": "звукоизоляция",
    "density": "плотность",
    "massdensity": "плотность",
    "concretestrengthclass": "класс бетона",
    "strengthclass": "класс бетона",
    "steelgrade": "марка стали",
    "coveringthickness": "толщина защитного слоя",
    "coatingthickness": "толщина покрытия",
    "reference": "марка",
    "status": "статус",
    "occupancytype": "назначение помещения",
    "name": "название",
    "longname": "полное название",
    "rus_position": "марка",
    "rus_number": "номер",
    "rus_thickness": "толщина",
    "rus_area": "площадь",
    "rus_height": "высота",
    "rus_finishceilingheight": "высота до потолка",
    "rus_firerating": "предел огнестойкости",
    "rus_strengthclass": "класс бетона",
    "rus_loadbearing": "признак «несущая конструкция»",
    "rus_name": "название",
}
# A wall and a slab are as «wide» as they are thick; a door is not.
_WIDTH_IS_THICKNESS: Final = frozenset({"WALL", "SLAB", "ROOF", "COVERING", "PLATE"})

_UNITS: Final[dict[str, str]] = {
    "m": "м",
    "mm": "мм",
    "cm": "см",
    "km": "км",
    "m2": "м²",
    "м2": "м²",
    "mm2": "мм²",
    "мм2": "мм²",
    "cm2": "см²",
    "см2": "см²",
    "m3": "м³",
    "м3": "м³",
    "kn": "кН",
    "kn/m": "кН/м",
    "kn/m2": "кН/м²",
    "кн/м2": "кН/м²",
    "kn*m": "кН·м",
    "pa": "Па",
    "kpa": "кПа",
    "mpa": "МПа",
    "kg": "кг",
    "t": "т",
    "kg/m3": "кг/м³",
    "кг/м3": "кг/м³",
    "w/(m2*k)": "Вт/(м²·°С)",
    "w/m2k": "Вт/(м²·°С)",
    "w/(m*k)": "Вт/(м·°С)",
    "w/mk": "Вт/(м·°С)",
    "m2*k/w": "м²·°С/Вт",
    "м2*°с/вт": "м²·°С/Вт",
    "pcs": "шт.",
    "шт": "шт.",
    "db": "дБ",
    "min": "мин",
    "deg": "°",
    "lux": "лк",
}

_NUMBER = re.compile(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?")
_QUOTED = re.compile(r"«[^»]*»|\"[^\"]*\"")
_CYRILLIC = re.compile(r"[А-Яа-яЁё]")
_LATIN = re.compile(r"[A-Za-z]")


def kind_words(ifc_entity: str | None) -> KindWords:
    kind = _kind(ifc_entity)
    return _KINDS.get(kind, ELEMENT)


def _kind(ifc_entity: str | None) -> str:
    name = (ifc_entity or "").strip().upper().removeprefix("IFC")
    for suffix in ("STANDARDCASE", "ELEMENTEDCASE"):
        name = name.removesuffix(suffix)
    return name


def field_words(
    property_name: str | None, *, property_set: str | None = None, ifc_entity: str | None = None
) -> str:
    """«площадь» for NetFloorArea. An unknown field keeps its own name in quotes."""

    name = (property_name or "").strip()
    if not name:
        return "значение"
    folded = name.casefold()
    if folded == "width":
        return "толщина" if _kind(ifc_entity) in _WIDTH_IS_THICKNESS else "ширина"
    known = _FIELDS.get(folded)
    if known is not None:
        return known
    if _CYRILLIC.search(name) and not property_set:
        return name
    return f"поле «{property_set}.{name}»" if property_set else f"поле «{name}»"


def unit_words(unit: str | None) -> str:
    token = normalize_unit_token(unit)
    exact_map = {
        "mPa": "мПа",
        "мПа": "мПа",
        "MPa": "МПа",
        "МПа": "МПа",
        "mN": "мН",
        "мН": "мН",
        "MN": "МН",
        "МН": "МН",
    }
    if token in exact_map:
        return exact_map[token]
    folded = token.casefold().replace("·", "*")
    if folded in {"mpa", "mn"}:
        return token
    return _UNITS.get(folded, token)


def plain_value(value: str | None, unit: str | None = None) -> str:
    """«20 м²» for ``20.0`` and ``m2``, «да» for ``True``."""

    text = (value or "").strip()
    if not text:
        return "не указано"
    folded = text.casefold()
    if folded in {"true", ".t."}:
        return "да"
    if folded in {"false", ".f."}:
        return "нет"
    if _NUMBER.fullmatch(text):
        text = _number(float(text))
    suffix = unit_words(unit)
    if not suffix or text.endswith(suffix):
        return text
    return f"{text}{suffix}" if suffix == "°" else f"{text} {suffix}"


def _number(value: float) -> str:
    rounded = round(value, 4)
    if value and not rounded:
        return f"{value:.2g}".replace(".", ",")
    text = f"{rounded:.4f}".rstrip("0").rstrip(".")
    return text.replace(".", ",")


def speaks_russian(text: str) -> bool:
    """Quoted names of files and elements do not decide the language of a sentence."""

    bare = _QUOTED.sub("", text)
    return len(_CYRILLIC.findall(bare)) > len(_LATIN.findall(bare))


__all__ = [
    "ELEMENT",
    "KindWords",
    "field_words",
    "kind_words",
    "plain_value",
    "speaks_russian",
    "unit_words",
]
