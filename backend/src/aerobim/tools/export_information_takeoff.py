"""CLI: deterministic Solibri-style Information Takeoff (ITO) from an IFC model."""

from __future__ import annotations

import argparse
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from aerobim.domain.information_takeoff import (
    DEFAULT_GROUP_BY,
    DEFAULT_TRACKED_PROPERTIES,
    InformationTakeoffResult,
    TakeoffElementRecord,
    build_information_takeoff,
    render_ito_csv,
)
from aerobim.infrastructure.adapters.ifc_file_open import open_ifc_session
from aerobim.tools._cli_base import run_cli

_NET_AREA_KEYS = ("NetArea", "NetSideArea", "NetFloorArea", "NetFootprintArea")
_GROSS_AREA_KEYS = ("GrossArea", "GrossSideArea", "GrossFloorArea", "GrossFootprintArea")
_VOLUME_KEYS = ("NetVolume", "GrossVolume")
_LENGTH_KEYS = ("Length",)


def _first_scalar(psets: Mapping[str, Any], keys: Sequence[str]) -> Any:
    for group in psets.values():
        if not isinstance(group, Mapping):
            continue
        for key in keys:
            if key in group and group[key] is not None:
                return group[key]
    return None


def _extract_material_name(element: Any, get_material: Any) -> str | None:
    try:
        material = get_material(element)
    except Exception:
        return None
    if material is None:
        return None
    name = getattr(material, "Name", None)
    if name:
        return str(name)
    layer_set = getattr(material, "ForLayerSet", None)
    if layer_set is not None and getattr(layer_set, "LayerSetName", None):
        return str(layer_set.LayerSetName)
    return None


def extract_takeoff_records_from_ifc(ifc_path: Path) -> tuple[TakeoffElementRecord, ...]:
    """Read IFC elements through ``open_ifc_session`` into flat ITO records."""

    if not ifc_path.is_file():
        raise FileNotFoundError(ifc_path)

    from ifcopenshell.util.element import get_container, get_material, get_psets, get_type

    records: list[TakeoffElementRecord] = []
    with open_ifc_session(ifc_path) as session:
        model = session.model
        for element in model.by_type("IfcElement"):
            guid = str(getattr(element, "GlobalId", "") or "")
            ifc_class = str(element.is_a())
            storey_name: str | None = None
            try:
                container = get_container(element, ifc_class="IfcBuildingStorey")
                if container is not None and getattr(container, "Name", None):
                    storey_name = str(container.Name)
            except Exception:
                storey_name = None

            object_type: str | None = None
            raw_obj_type = getattr(element, "ObjectType", None)
            if raw_obj_type:
                object_type = str(raw_obj_type)
            else:
                try:
                    elem_type = get_type(element)
                    if elem_type is not None and getattr(elem_type, "Name", None):
                        object_type = str(elem_type.Name)
                except Exception:
                    object_type = None

            try:
                psets = get_psets(element)
            except Exception:
                psets = {}

            fire_rating = _first_scalar(psets, ("FireRating",))
            load_bearing = _first_scalar(psets, ("LoadBearing",))
            is_external = _first_scalar(psets, ("IsExternal",))
            net_area = _first_scalar(psets, _NET_AREA_KEYS)
            gross_area = _first_scalar(psets, _GROSS_AREA_KEYS)
            net_volume = _first_scalar(psets, _VOLUME_KEYS)
            length = _first_scalar(psets, _LENGTH_KEYS)
            material_name = _extract_material_name(element, get_material)

            records.append(
                TakeoffElementRecord(
                    element_guid=guid,
                    ifc_class=ifc_class,
                    storey_name=storey_name,
                    object_type=object_type,
                    material=material_name,
                    fire_rating=None if fire_rating is None else str(fire_rating),
                    load_bearing=load_bearing,
                    is_external=is_external,
                    net_area_m2=net_area,
                    gross_area_m2=gross_area,
                    net_volume_m3=net_volume,
                    length_m=length,
                )
            )
    return tuple(records)


def run_ifc_information_takeoff(
    ifc_path: Path,
    *,
    group_by: Sequence[str] | None = None,
    tracked_properties: Sequence[str] | None = None,
) -> InformationTakeoffResult:
    """Extract elements and compute a deterministic Decimal ITO matrix."""

    records = extract_takeoff_records_from_ifc(ifc_path)
    return build_information_takeoff(
        records,
        group_by=tuple(group_by) if group_by else DEFAULT_GROUP_BY,
        tracked_properties=(
            tuple(tracked_properties) if tracked_properties else DEFAULT_TRACKED_PROPERTIES
        ),
        model_name=ifc_path.name,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ifc", type=Path, required=True, help="Path to IFC model")
    parser.add_argument("--format", choices=("json", "csv"), default="json", help="Output format")
    parser.add_argument(
        "--group-by",
        default=",".join(DEFAULT_GROUP_BY),
        help="Comma-separated grouping dimensions",
    )
    parser.add_argument(
        "--properties",
        default=",".join(DEFAULT_TRACKED_PROPERTIES),
        help="Comma-separated completeness properties",
    )
    parser.add_argument("--out", type=Path, default=None, help="Output file path")
    args = parser.parse_args(argv)

    def _run() -> int:
        group_by = [item.strip() for item in args.group_by.split(",") if item.strip()]
        props = [item.strip() for item in args.properties.split(",") if item.strip()]
        result = run_ifc_information_takeoff(
            args.ifc,
            group_by=group_by,
            tracked_properties=props,
        )
        if args.format == "csv":
            rendered = render_ito_csv(result)
        else:
            rendered = json.dumps(result.to_dict(), ensure_ascii=False, indent=2) + "\n"
        if args.out is not None:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(rendered, encoding="utf-8", newline="\n")
        else:
            print(rendered, end="")
        return 0

    return run_cli(_run)


if __name__ == "__main__":
    raise SystemExit(main())
