"""Requirements written in ordinary sentences of a design brief.

«Несущие стены — бетон B25, толщина не менее 200 мм» holds two of them. The
grammar is closed: a sentence is taken only when every word of it is known. An
unknown word usually narrows the subject («стены лестничных клеток»), and a rule
without it would accuse walls that nobody spoke about. Such a sentence is left
for a person, and the report names it.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from enum import StrEnum

from aerobim.domain.building_grades import FireRating, parse_concrete_class, parse_fire_rating
from aerobim.domain.document_intake import split_sentences
from aerobim.domain.mark_tables import ElementKind, is_mark
from aerobim.domain.models import (
    ComparisonOperator,
    ParsedRequirement,
    RequirementSource,
    RuleScope,
)
from aerobim.domain.quantity import parse_localized_number, parse_quantity


class ClauseQuantity(StrEnum):
    AREA = "area"
    THICKNESS = "thickness"
    HEIGHT = "height"
    WIDTH = "width"
    FIRE_RATING = "fire-rating"
    CONCRETE_CLASS = "concrete"
    THERMAL_RESISTANCE = "thermal"
    THERMAL_TRANSMITTANCE = "transmittance"


class Trait(StrEnum):
    LOAD_BEARING = "load-bearing"
    EXTERNAL = "external"
    INTERNAL = "internal"
    FIRE_BARRIER = "fire-barrier"
    PARTITION = "partition"
    LIVING = "living"


@dataclass(frozen=True)
class ClauseSubject:
    kinds: frozenset[ElementKind]
    """Empty when only a mark is named: it may belong to any element."""
    traits: frozenset[Trait] = frozenset()
    room: str = ""
    """Stem of the room name for «кухня», «спальня» and others."""
    marks: tuple[str, ...] = ()


@dataclass(frozen=True)
class RequirementClause:
    line: int
    """Number of the line in the text, from 1."""
    text: str
    """The line as it is written."""
    subject: ClauseSubject
    quantity: ClauseQuantity
    operator: ComparisonOperator
    written: str
    """The value as it is written: «200 мм», «REI 60»."""
    plain: bool = False
    """The sentence gives a bare value: neither «не менее» nor «не более»."""
    clear: bool = False
    """The size is asked for «в свету», and a model holds the size of the frame."""
    number: float | None = None
    """Metres, square metres, m²·K/W or the class of concrete."""
    rating: FireRating | None = None


@dataclass(frozen=True)
class ClauseScan:
    clauses: tuple[RequirementClause, ...]
    rest: str
    """The text without the sentences that were understood. Line numbers stay."""


_UNIT_OF = {
    ClauseQuantity.AREA: "area",
    ClauseQuantity.THICKNESS: "length",
    ClauseQuantity.HEIGHT: "length",
    ClauseQuantity.WIDTH: "length",
    ClauseQuantity.THERMAL_RESISTANCE: "resistance",
    ClauseQuantity.THERMAL_TRANSMITTANCE: "transmittance",
}
_BUILT = frozenset({ElementKind.WALL, ElementKind.SLAB, ElementKind.COLUMN, ElementKind.BEAM})
_OPENINGS = frozenset({ElementKind.DOOR, ElementKind.WINDOW})
ALLOWED_KINDS: dict[ClauseQuantity, frozenset[ElementKind]] = {
    ClauseQuantity.AREA: frozenset({ElementKind.ROOM, ElementKind.FLAT}),
    ClauseQuantity.THICKNESS: frozenset({ElementKind.WALL, ElementKind.SLAB}),
    ClauseQuantity.HEIGHT: _OPENINGS | {ElementKind.ROOM},
    ClauseQuantity.WIDTH: _OPENINGS,
    ClauseQuantity.FIRE_RATING: _BUILT | _OPENINGS,
    ClauseQuantity.CONCRETE_CLASS: _BUILT,
    ClauseQuantity.THERMAL_RESISTANCE: frozenset({ElementKind.WALL, ElementKind.WINDOW}),
    ClauseQuantity.THERMAL_TRANSMITTANCE: frozenset({ElementKind.WALL, ElementKind.WINDOW}),
}
GRADES = frozenset({ClauseQuantity.FIRE_RATING, ClauseQuantity.CONCRETE_CLASS})
_TRAIT_KINDS = {
    Trait.LOAD_BEARING: _BUILT,
    Trait.EXTERNAL: _BUILT | _OPENINGS,
    Trait.INTERNAL: _BUILT | _OPENINGS,
    Trait.FIRE_BARRIER: frozenset({ElementKind.WALL, ElementKind.SLAB, ElementKind.DOOR}),
    Trait.PARTITION: frozenset({ElementKind.WALL}),
    Trait.LIVING: frozenset({ElementKind.ROOM}),
}

_NUMBER = r"\d+(?:[  ]\d{3})*(?:[.,]\d+)?"
_UNITS = (
    ("resistance", r"\(?\s*(?:м|m)2\s*[·•*∙⋅.xх×]?\s*(?:°\s*)?[скkc]\s*\)?\s*/\s*(?:вт|w)"),
    ("transmittance", r"(?:вт|w)\s*/\s*\(?\s*(?:м|m)2\s*[·•*∙⋅.xх×]?\s*(?:°\s*)?[скkc]\s*\)?"),
    ("area", r"кв\.?\s?м(?:етр\w*)?|м2|m2|sqm"),
    ("mm", r"мм|mm|миллиметр\w*"),
    ("cm", r"см|cm|сантиметр\w*"),
    ("m", r"м|m|метр\w*"),
)
_VALUE = "|".join(rf"(?P<u_{name}>{unit})" for name, unit in _UNITS)
_NORM = (
    r"\(?\s*(?:(?:согласно|в\s+соответствии\s+с|по)\s+)?(?:требовани\w+\s+)?"
    r"(?:сп|гост|снип|сто|санпин)\s*(?:р\s*)?(?:№\s*)?\d[\d.\-]*(?:\*)?"
    r"(?:,?\s*(?:п\.|пункт\w*|табл\.|таблиц\w*|раздел\w*)\s*\d[\d.]*)*\s*\)?"
)
# The first alternative that matches wins, so phrases stand before single words.
_LEXICON: tuple[tuple[str, str], ...] = (
    ("skip", _NORM),
    # «ROOM-101» is a mark. «Плиты-220 мм» is a lost space, so Russian nouns are not here.
    ("mark", r"(?:room|space|wall|slab|door|window|column|beam)-\d[\w.\-]*"),
    ("fire", r"(?:r[eе]iw?s?|[eе]iw?s?|r[eе]|[eе]|r)\s?-?\s?\d{2,3}(?![\d.,]*\d)"),
    ("concrete", r"[bв]\s?\d{1,3}(?:[.,]\d)?|l?[cс]\d{1,2}/\d{1,3}"),
    ("number", rf"(?P<n>{_NUMBER})\s*(?:{_VALUE})(?!\w)"),
    (
        "q_thermal",
        r"(?:приведенн\w+\s+)?сопротивлени\w+\s+теплопередач\w+"
        r"|r[0oо](?:\s*(?:пр|тр|норм|усл))?|r(?=\s*(?:=|≥|>=|не\s+(?:менее|ниже)))",
    ),
    ("q_transmittance", r"коэффициент\w*\s+теплопередач\w+|u(?=\s*(?:=|≤|<=|не\s+(?:более|выше)))"),
    ("q_fire", r"(?:(?:предел|степен)\w*\s+)?огнестойкост\w+|fire\s+(?:rating|resistance)"),
    ("q_total", r"общ(?:ая|ей|ую)\s+площад\w+"),
    ("q_area", r"площад\w+|area"),
    ("q_thickness", r"толщин\w+|thickness"),
    ("q_height", r"высот\w+|height"),
    ("q_width", r"ширин\w+|width"),
    (
        "q_concrete",
        r"класс\w*\s+(?:прочности\s+)?бетона(?:\s+по\s+прочности)?(?:\s+на\s+сжатие)?"
        r"|класс\w*\s+(?:по\s+)?прочности(?:\s+бетона)?|бетон(?:а|ом|у)?(?:\s+класс\w*)?",
    ),
    ("more", r"(?:и|или)\s+(?:более|больше|выше)"),
    (
        "ge",
        r"не\s+(?:менее|меньше|ниже|тоньше|уже)(?:\s+чем)?|как\s+минимум|минимум|минимальн\w+"
        r"|от|(?:not|no)\s+(?:less|lower)\s+than|at\s+least|minimum",
    ),
    (
        "le",
        r"не\s+(?:более|больше|выше|шире|толще)(?:\s+чем)?|максимум|максимальн\w+"
        r"|не\s+(?:должн\w+\s+)?превыша\w+|до|(?:not|no)\s+(?:more|greater)\s+than"
        r"|at\s+most|maximum",
    ),
    ("clear", r"в\s+свету"),
    ("lt", r"(?:менее|меньше|ниже|тоньше|уже)(?:\s+чем)?"),
    ("gt", r"(?:более|больше|выше|толще|шире)(?:\s+чем)?"),
    ("ban", r"не\s+допуска\w+|недопустим\w+|запреща\w+|запрещен\w+"),
    ("ge", r"[≥]|>[=]"),
    ("le", r"[≤]|<[=]"),
    ("k_living", r"жил\w+\s+комнат\w*"),
    ("room:кухн+гостин", r"кухн\w+-гостин\w+"),
    ("room:кухн", r"кухн(?:я|и|е|ю|ей|ям|ями|ях)|кухонь|kitchens?"),
    ("room:спал", r"спальн\w+|спален|bedrooms?"),
    ("room:гостин", r"гостин(?:ая|ой|ую|ые|ых|ым)"),
    ("room:детск", r"детск(?:ая|ой|ую|ие|их|им)(?:\s+комнат\w*)?"),
    ("room:сануз", r"сануз(?:ел|ла|лов|лы|лах|лам|ле)"),
    ("room:ванн", r"ванн(?:ая|ой|ую|ые|ых|ым)(?:\s+комнат\w*)?"),
    ("room:коридор", r"коридор\w*"),
    ("room:прихож", r"прихож\w+"),
    ("room:кладов", r"кладов\w+"),
    ("room:кабинет", r"кабинет\w*"),
    ("room:тамбур", r"тамбур\w*"),
    ("room:гардероб", r"гардероб\w*"),
    ("ceiling", r"потолк(?:а|ов)"),
    ("k_flat", r"квартир\w*|кв\.(?=\s*\d)"),
    ("k_room", r"помещени\w+|комнат\w*|rooms?|spaces?|ifcspaces?"),
    (
        "k_slab",
        r"(?:плит\w*\s+)?(?:междуэтажн\w+\s+)?перекрыти\w+(?:\s+между\s+этажами)?"
        r"|плит(?:а|ы|е|у|ой|ам|ами|ах)?|slabs?|ifcslabs?",
    ),
    ("k_partition", r"перегород\w+|partitions?"),
    ("k_wall", r"стен(?:а|ы|е|у|ой|ам|ами|ах)?|walls?|ifcwalls?"),
    ("k_door", r"дверн\w+\s+блок\w*|двер(?:ь|и|ей|ям|ями|ях|ью)|doors?|ifcdoors?"),
    ("k_window", r"оконн\w+\s+блок\w*|окн(?:о|а|у|ом|ам|ами|ах)|окон|windows?|ifcwindows?"),
    ("k_column", r"колонн(?:а|ы|е|у|ой|ам|ами|ах)?|columns?|ifccolumns?"),
    ("k_beam", r"балк(?:а|и|е|у|ой|ам|ами|ах)|балок|beams?|ifcbeams?"),
    ("t_load-bearing", r"несущ(?:ая|ие|их|ей|им|ими|ую)|load-?bearing"),
    ("t_external", r"наружн\w+|внешн\w+|external|exterior"),
    ("t_internal", r"внутренн\w+|internal|interior"),
    ("t_fire-barrier", r"противопожарн\w+"),
    ("t_living", r"жил(?:ые|ых|ой|ая|ое|ым|ую)"),
    ("and", r"и|а\s+также|and"),
    (
        "skip",
        r"должн[аоы]|должен|быть|имеют|имеет|иметь|составля\w+|принят\w+|принима\w+|следует"
        r"|необходимо|предусм\w+|предусматрив\w+|обеспеч\w+|выполн\w+|назнач\w+|требу\w+"
        r"|примен\w+|марк(?:а|и|е|у|ой)|типа?|соответств\w+|фактическ\w+"
        r"|ограждающ\w+\s+конструкц\w+"
        r"|равн(?:а|о|ы|ой|ым|ую)|величин\w+|значени\w+|класс\w*|кажд\w+|все|всех|любо\w+"
        r"|с|со|из|в|во|на|для|у|при\s+этом|чем|а"
        r"|must|shall|should|have|has|be|is|are|of|the|an?|in|for|with|all|each|every|than",
    ),
    ("mark", r"(?:№|no\.?)?\s?(?:[a-zа-я]{1,6}[-.]?)?\d[\w.\-]*"),
    ("comma", r"[,;:]"),
    ("skip", r"[()«»\"'.=—–-]"),
)
_TOKEN = re.compile(
    "|".join(
        rf"(?P<t{index}>{pattern})" + ("" if pattern[-1] == "]" else r"(?!\w)")
        for index, (_name, pattern) in enumerate(_LEXICON)
    )
)
_CLAUSE_NUMBER = re.compile(r"^\s*(?:[-•–—*]\s*)?(?:п\.\s*)?(?:\d+(?:\.\d+)+[.)]?|\d+[.)])\s+")
_WORD_START = re.compile(r"\w")
_SI = {"mm": 0.001, "cm": 0.01, "m": 1.0}


@dataclass(frozen=True)
class _Token:
    name: str
    text: str
    unit: str = ""
    number: float | None = None


class _Unclear(Exception):
    """The sentence cannot be read in one way only."""


def _tokens(sentence: str) -> Iterator[_Token]:
    body = unicodedata.normalize("NFKC", sentence).replace("­", "")
    body = _CLAUSE_NUMBER.sub("", body.casefold().replace("ё", "е"), count=1)
    position = 0
    while position < len(body):
        if body[position].isspace():
            position += 1
            continue
        found = _TOKEN.match(body, position)
        # A match inside a word is no match: «комнат» in «комнатный».
        if found is None or (
            position and _WORD_START.match(body[position]) and _WORD_START.match(body[position - 1])
        ):
            raise _Unclear(body[position:])
        name = _LEXICON[int((found.lastgroup or "t0")[1:])][0]
        unit = next((unit for unit, _pattern in _UNITS if found.group(f"u_{unit}")), "")
        number = parse_localized_number(found.group("n")) if unit else None
        if unit and number is None:
            raise _Unclear(found.group())
        yield _Token(name, found.group().strip(), unit, number)
        position = found.end()


@dataclass
class _Reader:
    """Walks over the words of one sentence and binds every value to its subject."""

    line: int
    text: str
    clauses: list[RequirementClause] = field(default_factory=list)
    subjects: list[ClauseSubject] = field(default_factory=list)
    open_subject: bool = False
    traits: list[Trait] = field(default_factory=list)
    quantity: ClauseQuantity | None = None
    total: bool = False
    waiting: bool = False
    """A quantity is named, and its value has not come yet."""
    operator: ComparisonOperator | None = None
    clear: bool = False
    against: bool = False
    """«Менее 900 мм» is a demand only when the sentence forbids it."""
    banned: bool = False
    joined: bool = False
    last: int = 0
    """How many clauses the latest value gave."""

    def read(self, tokens: Iterator[_Token]) -> tuple[RequirementClause, ...]:
        for token in tokens:
            if token.name != "skip":
                self._take(token)
        if self.waiting or self.operator or self.traits or self.open_subject or self.clear:
            raise _Unclear("a part of the sentence has no value")
        if self.against is not self.banned:
            raise _Unclear("it is not clear what is forbidden")
        return tuple(self.clauses)

    def _take(self, token: _Token) -> None:
        name = token.name
        if name in {"ge", "le", "lt", "gt"}:
            self._size_in_the_word(token.text)
        if name in {"and", "comma"}:
            self.joined = True
            return
        if name[:2] == "k_" or name[:5] == "room:" or name == "ceiling":
            self._subject(name)
        elif name[:2] == "t_":
            self._trait(Trait(name[2:]))
        elif name[:2] == "q_":
            self._quantity(name[2:])
        elif name in {"ge", "le"}:
            self._compare(name)
        elif name in {"lt", "gt"}:
            # «Двери уже 900 мм не допускаются» demands 900 mm and more.
            if self.operator is not None:
                raise _Unclear(name)
            self._compare("ge" if name == "lt" else "le")
            self.against = True
        elif name == "ban":
            self.banned = True
        elif name == "clear":
            self._in_the_clear()
        elif name == "more":
            self._or_more()
        elif name == "mark":
            self._mark(token.text)
        else:
            self._value(token)
        self.joined = False

    def _subject(self, name: str) -> None:
        kind, traits, room = ElementKind.ROOM, list(self.traits), ""
        if name == "k_partition":
            kind = ElementKind.WALL
            traits.append(Trait.PARTITION)
        elif name == "k_living":
            traits.append(Trait.LIVING)
        elif name[:2] == "k_":
            kind = ElementKind(name[2:])
        elif name == "ceiling":
            if self.quantity is not ClauseQuantity.HEIGHT:
                raise _Unclear(name)
        else:
            room = name[5:]
        if any(kind not in _TRAIT_KINDS[trait] for trait in traits):
            raise _Unclear(name)
        subject = ClauseSubject(frozenset({kind}), frozenset(traits), room)
        if self.open_subject and subject == self.subjects[-1]:
            # «Wall IfcWall» names one thing twice.
            return
        if self.open_subject:
            # «стен и перегородок» is a list, «стены помещений» is not.
            if not self.joined or any(item.marks for item in self.subjects):
                raise _Unclear(name)
            self.subjects.append(subject)
        else:
            self.subjects = [subject]
        self.open_subject = True
        self.traits = []

    def _trait(self, trait: Trait) -> None:
        after_noun = self.open_subject and not self.waiting and not self.joined
        if not after_noun:
            if self.traits and self.joined:
                raise _Unclear(trait)
            self.traits.append(trait)
            return
        subject = self.subjects[-1]
        if not subject.kinds <= _TRAIT_KINDS[trait]:
            raise _Unclear(trait)
        self.subjects[-1] = replace(subject, traits=subject.traits | {trait})

    def _quantity(self, name: str) -> None:
        quantity = ClauseQuantity.AREA if name == "total" else _QUANTITIES[name]
        # «сопротивление теплопередаче не менее R = 3,5» names it twice.
        if self.waiting and self.quantity is not quantity:
            raise _Unclear(name)
        self.total = name == "total"
        self.quantity = quantity
        self.waiting = True

    def _size_in_the_word(self, text: str) -> None:
        """«Стены не тоньше 200 мм» names the thickness without the word itself."""

        quantity = next((_SIZE_WORDS[word] for word in text.split() if word in _SIZE_WORDS), None)
        if quantity is None or self.waiting and self.quantity is quantity:
            return
        if self.waiting:
            raise _Unclear(text)
        self.quantity = quantity
        self.waiting = True

    def _compare(self, name: str) -> None:
        operator = _OPERATORS[name]
        if self.operator not in (None, operator):
            raise _Unclear(name)
        self.operator = operator

    def _or_more(self) -> None:
        if not self.last or not self.clauses[-1].plain or self.operator is not None:
            raise _Unclear("more")
        self.clauses[-self.last :] = [
            replace(clause, operator=ComparisonOperator.GREATER_OR_EQUAL, plain=False)
            for clause in self.clauses[-self.last :]
        ]

    def _in_the_clear(self) -> None:
        if self.waiting:
            self.clear = True
            return
        if not self.last or self.quantity not in _CLEAR_SIZES:
            raise _Unclear("clear")
        self.clauses[-self.last :] = [
            replace(clause, clear=True) for clause in self.clauses[-self.last :]
        ]

    def _mark(self, text: str) -> None:
        mark = re.sub(r"^(?:№|no\.?)\s?", "", text).rstrip(".").upper()
        letters = any(char.isalpha() for char in mark)
        # «от 2,7 до 3 м»: a number after «от» is a bound, not a room.
        if not is_mark(mark) or self.operator is not None:
            raise _Unclear(text)
        if not self.open_subject:
            if not letters:
                raise _Unclear(text)
            self.subjects = [ClauseSubject(frozenset())]
            self.open_subject = True
        subject = self.subjects[-1]
        numbered = subject.kinds <= {ElementKind.ROOM, ElementKind.FLAT}
        if len(self.subjects) > 1 or not (letters or numbered) or "-" in mark and not letters:
            raise _Unclear(text)
        self.subjects[-1] = replace(subject, marks=(*subject.marks, mark))

    def _value(self, token: _Token) -> None:
        if token.name == "concrete" and self.quantity is not ClauseQuantity.CONCRETE_CLASS:
            # «В10» without the word «бетон» is a mark.
            self._mark(token.text)
            return
        quantity, number, rating = self._measure(token)
        if not self.subjects:
            raise _Unclear(token.text)
        operator = self.operator
        if rating is not None and operator is None:
            operator = ComparisonOperator.GREATER_OR_EQUAL
        if rating is not None and operator is not ComparisonOperator.GREATER_OR_EQUAL:
            raise _Unclear(token.text)
        # A bare value of the heat protection is its limit: a warmer wall is no violation.
        operator = operator or _HEAT_LIMITS.get(quantity)
        if self.clear and quantity not in _CLEAR_SIZES:
            raise _Unclear(token.text)
        for subject in self.subjects:
            if not self._makes_sense(subject, quantity):
                raise _Unclear(token.text)
            self.clauses.append(
                RequirementClause(
                    line=self.line,
                    text=self.text,
                    subject=subject,
                    quantity=quantity,
                    operator=operator or ComparisonOperator.EQUALS,
                    written=_written(self.text, token.text),
                    plain=operator is None,
                    clear=self.clear,
                    number=number,
                    rating=rating,
                )
            )
        self.last = len(self.subjects)
        self.quantity = quantity
        self.operator = None
        self.waiting = self.open_subject = self.clear = False

    def _measure(self, token: _Token) -> tuple[ClauseQuantity, float | None, FireRating | None]:
        rating, number = None, token.number
        if token.name == "fire":
            quantity = ClauseQuantity.FIRE_RATING
            rating = parse_fire_rating(token.text)
        elif token.name == "concrete":
            quantity = ClauseQuantity.CONCRETE_CLASS
            number = parse_concrete_class(token.text)
        elif token.unit in {"mm", "cm", "m"}:
            if self.quantity is None or _UNIT_OF.get(self.quantity) != "length":
                raise _Unclear(token.text)
            quantity = self.quantity
        else:
            quantity = _BY_UNIT[token.unit]
        if self.waiting and self.quantity is not quantity or (number is None and rating is None):
            raise _Unclear(token.text)
        if token.unit and number is not None:
            number *= _SI.get(token.unit, 1.0)
        return quantity, number, rating

    def _makes_sense(self, subject: ClauseSubject, quantity: ClauseQuantity) -> bool:
        if not subject.kinds <= ALLOWED_KINDS[quantity]:
            return False
        if quantity is not ClauseQuantity.AREA or subject.kinds == {ElementKind.FLAT}:
            return True
        # «Общая площадь помещений» is a sum, and «площадь помещений» alone does
        # not say whether a closet is meant too.
        limited = bool(subject.marks or subject.room or subject.traits)
        return bool(subject.marks) if self.total else limited


_QUANTITIES = {
    "area": ClauseQuantity.AREA,
    "thickness": ClauseQuantity.THICKNESS,
    "height": ClauseQuantity.HEIGHT,
    "width": ClauseQuantity.WIDTH,
    "fire": ClauseQuantity.FIRE_RATING,
    "concrete": ClauseQuantity.CONCRETE_CLASS,
    "thermal": ClauseQuantity.THERMAL_RESISTANCE,
    "transmittance": ClauseQuantity.THERMAL_TRANSMITTANCE,
}
_BY_UNIT = {
    "area": ClauseQuantity.AREA,
    "resistance": ClauseQuantity.THERMAL_RESISTANCE,
    "transmittance": ClauseQuantity.THERMAL_TRANSMITTANCE,
}
_SIZE_WORDS = {
    "уже": ClauseQuantity.WIDTH,
    "шире": ClauseQuantity.WIDTH,
    "тоньше": ClauseQuantity.THICKNESS,
    "толще": ClauseQuantity.THICKNESS,
}
_CLEAR_SIZES = frozenset({ClauseQuantity.WIDTH, ClauseQuantity.HEIGHT})
_HEAT_LIMITS = {
    ClauseQuantity.THERMAL_RESISTANCE: ComparisonOperator.GREATER_OR_EQUAL,
    ClauseQuantity.THERMAL_TRANSMITTANCE: ComparisonOperator.LESS_OR_EQUAL,
}
_OPERATORS = {
    "ge": ComparisonOperator.GREATER_OR_EQUAL,
    "le": ComparisonOperator.LESS_OR_EQUAL,
}


def _written(sentence: str, value: str) -> str:
    """The value in its original letters."""

    plain = unicodedata.normalize("NFKC", sentence)
    start = plain.casefold().replace("ё", "е").find(value)
    return " ".join((plain[start : start + len(value)] if start >= 0 else value).split())


def read_clauses(text: str) -> ClauseScan:
    """Take the requirements of a text, one sentence at a time."""

    clauses: list[RequirementClause] = []
    rest: list[str] = []
    for number, line in enumerate(text.splitlines(), start=1):
        whole = line.strip()
        if not whole or whole.startswith("#") or "|" in whole:
            rest.append(line)
            continue
        left: list[str] = []
        for sentence in split_sentences(whole):
            try:
                found = _Reader(line=number, text=whole).read(_tokens(sentence))
            except _Unclear:
                found = ()
            clauses.extend(found)
            if not found:
                left.append(sentence)
        rest.append(" ".join(left))
    return ClauseScan(tuple(clauses), "\n".join(rest))


_ENTITIES = {
    ElementKind.WALL: ("IFCWALL", "Pset_WallCommon", "Qto_WallBaseQuantities"),
    ElementKind.SLAB: ("IFCSLAB", "Pset_SlabCommon", "Qto_SlabBaseQuantities"),
    ElementKind.ROOM: ("IFCSPACE", "Pset_SpaceCommon", "Qto_SpaceBaseQuantities"),
    ElementKind.FLAT: ("IFCZONE", None, None),
    ElementKind.DOOR: ("IFCDOOR", "Pset_DoorCommon", None),
    ElementKind.WINDOW: ("IFCWINDOW", "Pset_WindowCommon", None),
    ElementKind.COLUMN: ("IFCCOLUMN", "Pset_ColumnCommon", None),
    ElementKind.BEAM: ("IFCBEAM", "Pset_BeamCommon", None),
}
_PROPERTIES = {
    ClauseQuantity.AREA: "NetFloorArea",
    ClauseQuantity.THICKNESS: "Width",
    ClauseQuantity.HEIGHT: "Height",
    ClauseQuantity.WIDTH: "OverallWidth",
    ClauseQuantity.FIRE_RATING: "FireRating",
    ClauseQuantity.CONCRETE_CLASS: "StrengthClass",
    ClauseQuantity.THERMAL_RESISTANCE: "ThermalTransmittance",
    ClauseQuantity.THERMAL_TRANSMITTANCE: "ThermalTransmittance",
}
_THERMAL = frozenset({ClauseQuantity.THERMAL_RESISTANCE, ClauseQuantity.THERMAL_TRANSMITTANCE})
_COMMON_SET = _THERMAL | {ClauseQuantity.FIRE_RATING}
_PLURAL = {
    ElementKind.WALL: "стены",
    ElementKind.SLAB: "плиты",
    ElementKind.ROOM: "помещения",
    ElementKind.DOOR: "двери",
    ElementKind.WINDOW: "окна",
    ElementKind.COLUMN: "колонны",
    ElementKind.BEAM: "балки",
}
_ADJECTIVES = {
    Trait.LOAD_BEARING: "несущие",
    Trait.EXTERNAL: "наружные",
    Trait.INTERNAL: "внутренние",
    Trait.FIRE_BARRIER: "противопожарные",
    Trait.LIVING: "жилые",
}
_ROOM_NAMES = {
    "кухн+гостин": "кухни-гостиные",
    "кухн": "кухни",
    "спал": "спальни",
    "гостин": "гостиные",
    "детск": "детские",
    "сануз": "санузлы",
    "ванн": "ванные",
    "коридор": "коридоры",
    "прихож": "прихожие",
    "кладов": "кладовые",
    "кабинет": "кабинеты",
    "тамбур": "тамбуры",
    "гардероб": "гардеробы",
}


def subject_words(subject: ClauseSubject) -> str:
    """«несущие стены», «кухни», «СТ-1». Empty when the demand is about all elements."""

    if subject.marks:
        return ", ".join(subject.marks)
    words = [word for trait, word in _ADJECTIVES.items() if trait in subject.traits]
    if subject.room:
        noun = _ROOM_NAMES[subject.room]
    elif Trait.PARTITION in subject.traits:
        noun = "перегородки"
    elif words:
        noun = " и ".join(_PLURAL[kind] for kind in sorted(subject.kinds))
    else:
        return ""
    return " ".join([*words, noun])


def requirement_of(
    clause: RequirementClause, source: RequirementSource, *, rule_id: str
) -> ParsedRequirement:
    """The clause as a row of the requirement list of the report."""

    kind = next(iter(clause.subject.kinds)) if len(clause.subject.kinds) == 1 else None
    entity, common_set, quantity_set = _ENTITIES[kind] if kind else (None, None, None)
    graded = clause.quantity in GRADES
    property_set = common_set if clause.quantity in _COMMON_SET else quantity_set
    if clause.quantity is ClauseQuantity.CONCRETE_CLASS:
        property_set = "Pset_ConcreteElementGeneral"
    property_name = _PROPERTIES[clause.quantity]
    if clause.quantity is ClauseQuantity.HEIGHT and kind is not ElementKind.ROOM:
        property_name = "OverallHeight"
    value, unit = clause.written, None
    if not graded:
        number = re.match(_NUMBER, clause.written)
        value = (
            number.group().replace("\xa0", "").replace(" ", "").replace(",", ".") if number else ""
        )
        unit = clause.written[number.end() :].strip() if number else None
    return ParsedRequirement(
        rule_id=rule_id,
        ifc_entity=entity,
        rule_scope=(
            RuleScope.IFC_PROPERTY
            if graded or clause.quantity in _THERMAL
            else RuleScope.IFC_QUANTITY
        ),
        target_ref=subject_words(clause.subject) or None,
        property_set=property_set,
        property_name=property_name,
        operator=clause.operator,
        expected_value=value,
        unit=unit,
        source=str(source.path) if source.path else source.source_kind.value,
        source_kind=source.source_kind,
        evidence_text=clause.text,
        quantity=parse_quantity(float(value), unit) if unit else None,
    )


__all__ = [
    "ALLOWED_KINDS",
    "GRADES",
    "ClauseQuantity",
    "ClauseScan",
    "ClauseSubject",
    "RequirementClause",
    "Trait",
    "read_clauses",
    "requirement_of",
    "subject_words",
]
