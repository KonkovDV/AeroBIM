"""Tests for deterministic Solibri-style Information Takeoff (ITO)."""

from __future__ import annotations

import csv
import io
from decimal import Decimal

import pytest

from aerobim.domain.information_takeoff import (
    UNASSIGNED_LABEL,
    TakeoffElementRecord,
    build_information_takeoff,
    render_ito_csv,
)


def test_decimal_takeoff_avoids_float_drift_and_counts_missing() -> None:
    records = (
        TakeoffElementRecord(
            element_guid="g-2",
            ifc_class="IfcWall",
            storey_name="L1",
            object_type="W-200",
            fire_rating="REI60",
            material="Concrete",
            net_area_m2="0.1",
            net_volume_m3="1.25",
        ),
        TakeoffElementRecord(
            element_guid="g-1",
            ifc_class="IfcWall",
            storey_name="L1",
            object_type="W-200",
            fire_rating=None,
            material="Concrete",
            net_area_m2="0.2",
            net_volume_m3=None,
        ),
        TakeoffElementRecord(
            element_guid="g-3",
            ifc_class="IfcSlab",
            storey_name=None,
            object_type="S-180",
            fire_rating="REI90",
            material="Concrete",
            net_area_m2="float('nan')",  # invalid -> treated as missing
            net_volume_m3="nan",
        ),
    )
    res_a = build_information_takeoff(records, model_name="demo.ifc")
    res_b = build_information_takeoff(tuple(reversed(records)), model_name="demo.ifc")

    assert res_a.digest_sha256 == res_b.digest_sha256
    assert res_a.writes_summary_passed is False
    assert res_a.total_elements == 3
    assert res_a.totals["net_area_m2"].total == Decimal("0.3")
    assert res_a.totals["net_area_m2"].populated_count == 2
    assert res_a.totals["net_area_m2"].missing_count == 1
    assert res_a.totals["net_volume_m3"].total == Decimal("1.25")
    assert res_a.totals["net_volume_m3"].missing_count == 2

    wall_group = next(row for row in res_a.groups if row.group_key["ifc_class"] == "IfcWall")
    assert wall_group.sample_guids == ("g-1", "g-2")
    fire_comp = next(c for c in wall_group.completeness if c.property_name == "fire_rating")
    assert fire_comp.populated_count == 1
    assert fire_comp.missing_count == 1
    assert fire_comp.completeness_ratio == Decimal("0.5000")

    slab_group = next(row for row in res_a.groups if row.group_key["ifc_class"] == "IfcSlab")
    assert slab_group.group_key["storey_name"] == UNASSIGNED_LABEL


def test_ito_rejects_unknown_grouping_dimension() -> None:
    with pytest.raises(ValueError, match="unsupported group_by"):
        build_information_takeoff((), group_by=("nonexistent_field",))


def test_ito_csv_neutralizes_spreadsheet_formula_injection() -> None:
    records = (
        TakeoffElementRecord(
            element_guid="g-inj",
            ifc_class="IfcWall",
            storey_name="=CMD|' /C calc'!A0",
            object_type="+SUM(1,2)",
            net_area_m2="12.5",
        ),
    )
    result = build_information_takeoff(records)
    csv_text = render_ito_csv(result)
    rows = list(csv.reader(io.StringIO(csv_text)))
    assert len(rows) == 2
    assert rows[1][0].startswith("'=CMD")
    assert rows[1][2].startswith("'+SUM")
    assert rows[1][4] == "12.5"
