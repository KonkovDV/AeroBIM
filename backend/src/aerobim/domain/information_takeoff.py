"""Deterministic Solibri-style Information Takeoff (ITO) from declared IFC values.

Groups IFC elements by configurable property dimensions and computes exact
``Decimal`` totals alongside explicit populated/missing counts. Missing values
are counted as missing and never imputed or silently dropped.

Verdict invariant (ADR-001): ITO is an analytical inventory export; it never
writes ``summary.passed`` or ``summary.outcome``.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Final

ITO_SCHEMA_VERSION: Final = "1.0.0"
UNASSIGNED_LABEL: Final = "<UNASSIGNED>"
DEFAULT_GROUP_BY: Final[tuple[str, ...]] = ("storey_name", "ifc_class", "object_type")
DEFAULT_TRACKED_PROPERTIES: Final[tuple[str, ...]] = (
    "fire_rating",
    "material",
    "load_bearing",
)
SUPPORTED_GROUP_FIELDS: Final[tuple[str, ...]] = (
    "storey_name",
    "ifc_class",
    "object_type",
    "material",
    "fire_rating",
    "load_bearing",
    "is_external",
)
_SAMPLE_GUID_LIMIT: Final = 25
_RATIO_QUANT: Final = Decimal("0.0001")
_ZERO: Final = Decimal("0")
_CSV_FORMULA_PREFIXES: Final[tuple[str, ...]] = ("=", "+", "-", "@", "\t", "\r")
_CLAIM_BOUNDARY: Final = (
    "deterministic IFC element takeoff from declared Qto/Pset values; "
    "missing values are counted as missing and never imputed"
)


@dataclass(frozen=True)
class TakeoffElementRecord:
    """Flat representation of one IFC element for deterministic ITO grouping."""

    element_guid: str
    ifc_class: str
    storey_name: str | None = None
    object_type: str | None = None
    material: str | None = None
    fire_rating: str | None = None
    load_bearing: bool | str | None = None
    is_external: bool | str | None = None
    net_area_m2: Decimal | int | float | str | None = None
    gross_area_m2: Decimal | int | float | str | None = None
    net_volume_m3: Decimal | int | float | str | None = None
    length_m: Decimal | int | float | str | None = None
    extra_properties: Mapping[str, str | int | float | bool | Decimal | None] | None = None


@dataclass(frozen=True)
class PropertyCompleteness:
    """Fill-rate statistics for one tracked property across a group or model."""

    property_name: str
    populated_count: int
    missing_count: int
    completeness_ratio: Decimal

    def to_dict(self) -> dict[str, object]:
        return {
            "property_name": self.property_name,
            "populated_count": self.populated_count,
            "missing_count": self.missing_count,
            "completeness_ratio": str(self.completeness_ratio),
        }


@dataclass(frozen=True)
class QuantityAccumulatorSummary:
    """Exact Decimal sum and explicit missingness for one quantity metric."""

    total: Decimal | None
    populated_count: int
    missing_count: int

    def to_dict(self) -> dict[str, object]:
        return {
            "total": None if self.total is None else str(self.total),
            "populated_count": self.populated_count,
            "missing_count": self.missing_count,
        }


@dataclass(frozen=True)
class TakeoffGroupRow:
    """One deterministic row in an Information Takeoff matrix."""

    group_key: dict[str, str]
    element_count: int
    net_area_m2: QuantityAccumulatorSummary
    gross_area_m2: QuantityAccumulatorSummary
    net_volume_m3: QuantityAccumulatorSummary
    length_m: QuantityAccumulatorSummary
    completeness: tuple[PropertyCompleteness, ...]
    sample_guids: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "group_key": dict(self.group_key),
            "element_count": self.element_count,
            "net_area_m2": self.net_area_m2.to_dict(),
            "gross_area_m2": self.gross_area_m2.to_dict(),
            "net_volume_m3": self.net_volume_m3.to_dict(),
            "length_m": self.length_m.to_dict(),
            "completeness": [item.to_dict() for item in self.completeness],
            "sample_guids": list(self.sample_guids),
        }


@dataclass(frozen=True)
class InformationTakeoffResult:
    """Complete ITO matrix, overall totals, fill-rates, and canonical SHA-256."""

    schema_version: str
    model_name: str | None
    group_by: tuple[str, ...]
    tracked_properties: tuple[str, ...]
    total_elements: int
    groups: tuple[TakeoffGroupRow, ...]
    totals: dict[str, QuantityAccumulatorSummary]
    overall_completeness: tuple[PropertyCompleteness, ...]
    digest_sha256: str
    writes_summary_passed: bool = False
    claim_boundary: str = _CLAIM_BOUNDARY

    def to_dict(self) -> dict[str, object]:
        return {
            "artifact_type": "information_takeoff",
            "schema_version": self.schema_version,
            "model_name": self.model_name,
            "group_by": list(self.group_by),
            "tracked_properties": list(self.tracked_properties),
            "total_elements": self.total_elements,
            "groups": [row.to_dict() for row in self.groups],
            "totals": {name: summary.to_dict() for name, summary in self.totals.items()},
            "overall_completeness": [item.to_dict() for item in self.overall_completeness],
            "digest_sha256": self.digest_sha256,
            "writes_summary_passed": self.writes_summary_passed,
            "claim_boundary": self.claim_boundary,
        }


def _to_decimal(val: Decimal | int | float | str | None) -> Decimal | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, Decimal):
        return val if val.is_finite() else None
    raw = str(val).strip()
    if not raw:
        return None
    try:
        dec = Decimal(raw)
    except InvalidOperation:
        return None
    if not dec.is_finite():
        return None
    return dec


def _normalize_label(val: object) -> str | None:
    if val is None:
        return None
    if isinstance(val, bool):
        return "true" if val else "false"
    text = str(val).strip()
    return text or None


def _field_value(record: TakeoffElementRecord, field_name: str) -> object:
    if field_name == "storey_name":
        return record.storey_name
    if field_name == "ifc_class":
        return record.ifc_class
    if field_name == "object_type":
        return record.object_type
    if field_name == "material":
        return record.material
    if field_name == "fire_rating":
        return record.fire_rating
    if field_name == "load_bearing":
        return record.load_bearing
    if field_name == "is_external":
        return record.is_external
    if record.extra_properties and field_name in record.extra_properties:
        return record.extra_properties[field_name]
    return None


def _ratio(populated: int, total: int) -> Decimal:
    if total <= 0:
        return _ZERO.quantize(_RATIO_QUANT)
    return (Decimal(populated) / Decimal(total)).quantize(_RATIO_QUANT, rounding=ROUND_HALF_UP)


def _summarize_quantity(
    records: Sequence[TakeoffElementRecord],
    attr_name: str,
) -> QuantityAccumulatorSummary:
    total: Decimal | None = None
    populated = 0
    missing = 0
    for record in records:
        value = _to_decimal(getattr(record, attr_name))
        if value is None:
            missing += 1
            continue
        populated += 1
        total = value if total is None else total + value
    return QuantityAccumulatorSummary(
        total=total,
        populated_count=populated,
        missing_count=missing,
    )


def _summarize_completeness(
    records: Sequence[TakeoffElementRecord],
    tracked_properties: Sequence[str],
) -> tuple[PropertyCompleteness, ...]:
    total = len(records)
    rows: list[PropertyCompleteness] = []
    for prop_name in tracked_properties:
        populated = sum(
            1 for record in records if _normalize_label(_field_value(record, prop_name)) is not None
        )
        missing = total - populated
        rows.append(
            PropertyCompleteness(
                property_name=prop_name,
                populated_count=populated,
                missing_count=missing,
                completeness_ratio=_ratio(populated, total),
            )
        )
    return tuple(rows)


def neutralize_csv_cell(value: str) -> str:
    """Prefix spreadsheet formula triggers (including after leading whitespace/newlines)."""

    if not value:
        return value
    if value.startswith(_CSV_FORMULA_PREFIXES):
        return "'" + value
    stripped = value.lstrip(" \t\r\n")
    if stripped and stripped.startswith(_CSV_FORMULA_PREFIXES):
        return "'" + value
    return value


def _neutralize_csv_cell(value: str) -> str:
    return neutralize_csv_cell(value)


def build_information_takeoff(
    records: Sequence[TakeoffElementRecord],
    *,
    group_by: Sequence[str] = DEFAULT_GROUP_BY,
    tracked_properties: Sequence[str] = DEFAULT_TRACKED_PROPERTIES,
    model_name: str | None = None,
) -> InformationTakeoffResult:
    """Aggregate IFC element records into a deterministic Decimal ITO matrix."""

    group_fields = tuple(field.strip() for field in group_by if field.strip())
    if not group_fields:
        raise ValueError("group_by must contain at least one field")
    unknown = [field for field in group_fields if field not in SUPPORTED_GROUP_FIELDS]
    if unknown:
        raise ValueError(
            f"unsupported group_by field(s): {unknown}; supported={list(SUPPORTED_GROUP_FIELDS)}"
        )

    tracked = tuple(dict.fromkeys(prop.strip() for prop in tracked_properties if prop.strip()))
    buckets: dict[tuple[str, ...], list[TakeoffElementRecord]] = {}
    for record in records:
        key_tuple = tuple(
            _normalize_label(_field_value(record, field_name)) or UNASSIGNED_LABEL
            for field_name in group_fields
        )
        buckets.setdefault(key_tuple, []).append(record)

    groups: list[TakeoffGroupRow] = []
    for key_tuple in sorted(buckets.keys()):
        bucket = buckets[key_tuple]
        guids = tuple(sorted({rec.element_guid for rec in bucket if rec.element_guid}))[
            :_SAMPLE_GUID_LIMIT
        ]
        groups.append(
            TakeoffGroupRow(
                group_key=dict(zip(group_fields, key_tuple, strict=True)),
                element_count=len(bucket),
                net_area_m2=_summarize_quantity(bucket, "net_area_m2"),
                gross_area_m2=_summarize_quantity(bucket, "gross_area_m2"),
                net_volume_m3=_summarize_quantity(bucket, "net_volume_m3"),
                length_m=_summarize_quantity(bucket, "length_m"),
                completeness=_summarize_completeness(bucket, tracked),
                sample_guids=guids,
            )
        )

    totals = {
        name: _summarize_quantity(records, name)
        for name in ("net_area_m2", "gross_area_m2", "net_volume_m3", "length_m")
    }
    overall_completeness = _summarize_completeness(records, tracked)

    digest_payload = {
        "schema_version": ITO_SCHEMA_VERSION,
        "group_by": list(group_fields),
        "tracked_properties": list(tracked),
        "groups": [row.to_dict() for row in groups],
        "totals": {name: summary.to_dict() for name, summary in totals.items()},
        "overall_completeness": [item.to_dict() for item in overall_completeness],
    }
    canonical = json.dumps(
        digest_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    return InformationTakeoffResult(
        schema_version=ITO_SCHEMA_VERSION,
        model_name=model_name,
        group_by=group_fields,
        tracked_properties=tracked,
        total_elements=len(records),
        groups=tuple(groups),
        totals=totals,
        overall_completeness=overall_completeness,
        digest_sha256=digest,
        writes_summary_passed=False,
        claim_boundary=_CLAIM_BOUNDARY,
    )


def render_ito_csv(result: InformationTakeoffResult, *, utf8_bom: bool = False) -> str:
    """Render an ITO matrix as RFC 4180 CSV with formula-injection neutralization."""

    buffer = io.StringIO()
    if utf8_bom:
        buffer.write("\ufeff")
    writer = csv.writer(buffer, lineterminator="\n")
    headers = [
        *result.group_by,
        "element_count",
        "net_area_m2",
        "net_area_m2_missing",
        "gross_area_m2",
        "gross_area_m2_missing",
        "net_volume_m3",
        "net_volume_m3_missing",
        "length_m",
        "length_m_missing",
    ]
    for prop_name in result.tracked_properties:
        headers.append(f"completeness_{prop_name}")
    headers.append("sample_guids")
    writer.writerow(headers)

    for row in result.groups:
        completeness_by_prop = {
            item.property_name: str(item.completeness_ratio) for item in row.completeness
        }
        csv_row = [
            *(
                _neutralize_csv_cell(row.group_key.get(field, UNASSIGNED_LABEL))
                for field in result.group_by
            ),
            str(row.element_count),
            "" if row.net_area_m2.total is None else str(row.net_area_m2.total),
            str(row.net_area_m2.missing_count),
            "" if row.gross_area_m2.total is None else str(row.gross_area_m2.total),
            str(row.gross_area_m2.missing_count),
            "" if row.net_volume_m3.total is None else str(row.net_volume_m3.total),
            str(row.net_volume_m3.missing_count),
            "" if row.length_m.total is None else str(row.length_m.total),
            str(row.length_m.missing_count),
            *(
                completeness_by_prop.get(prop_name, "0.0000")
                for prop_name in result.tracked_properties
            ),
            _neutralize_csv_cell(";".join(row.sample_guids)),
        ]
        writer.writerow(csv_row)
    return buffer.getvalue()


__all__ = [
    "DEFAULT_GROUP_BY",
    "DEFAULT_TRACKED_PROPERTIES",
    "ITO_SCHEMA_VERSION",
    "SUPPORTED_GROUP_FIELDS",
    "UNASSIGNED_LABEL",
    "InformationTakeoffResult",
    "PropertyCompleteness",
    "QuantityAccumulatorSummary",
    "TakeoffElementRecord",
    "build_information_takeoff",
    "render_ito_csv",
]
