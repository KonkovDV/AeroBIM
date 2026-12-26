"""CLI: deterministic Solibri-style Information Takeoff (ITO) from an IFC model."""

from __future__ import annotations

import argparse
import json
import math
from collections.abc import Mapping, Sequence
from decimal import Decimal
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

_NET_AREA_KEYS = ("NetArea", "NetSideArea", "NetFloorArea", "NetFootprintArea", "Area")
_GROSS_AREA_KEYS = ("GrossArea", "GrossSideArea", "GrossFloorArea", "GrossFootprintArea")
_NET_VOLUME_KEYS = ("NetVolume",)
_LENGTH_KEYS = ("Length",)
_SKIP_CLASSES = (
    "IfcOpeningElement",
    "IfcFeatureElementSubtraction",
    "IfcVirtualElement",
)


def _scale_decimal(model: Any, unit_type: str) -> Decimal:
    from ifcopenshell.util.unit import calculate_unit_scale

    raw = calculate_unit_scale(model, unit_type)
    val = float(raw)
    if not math.isfinite(val) or val <= 0:
        raise ValueError(f"Invalid IFC unit scale for {unit_type}: {raw!r}")
    return Decimal(str(val))


def _scaled_decimal_value(raw: Any, factor: Decimal) -> Decimal | None:
    if raw is None or isinstance(raw, bool):
        return None
    try:
        dec = Decimal(str(raw).strip().replace(",", "."))
    except Exception:
        return None
    if not dec.is_finite():
        return None
    return dec * factor


def _first_scalar(
    psets: Mapping[str, Any],
    keys: Sequence[str],
    *,
    prefer_qto: bool = False,
) -> Any:
    ordered_names = sorted(psets.keys())
    if prefer_qto:
        ordered_names = [
            *(name for name in ordered_names if name.startswith("Qto_")),
            *(name for name in ordered_names if not name.startswith("Qto_")),
        ]
    for group_name in ordered_names:
        group = psets[group_name]
        if not isinstance(group, Mapping):
            continue
        for key in keys:
            if key in group and group[key] is not None:
                return group[key]
    return None


def _is_decomposed_aggregate(element: Any) -> bool:
    for rel in getattr(element, "IsDecomposedBy", None) or ():
        related = getattr(rel, "RelatedObjects", None) or ()
        if any(hasattr(obj, "is_a") and obj.is_a("IfcElement") for obj in related):
            return True
    return False


def _extract_material_name(element: Any, get_material: Any) -> str | None:
    try:
        material = get_material(element)
    except Exception:
        return None
    if material is None:
        return None
    for attr in ("Name", "LayerSetName", "Description"):
        val = getattr(material, attr, None)
        if val:
            return str(val)
    for usage_attr in ("ForLayerSet", "ForProfileSet"):
        nested = getattr(material, usage_attr, None)
        if nested is not None:
            for attr in ("LayerSetName", "ProfileSetName", "Name"):
                val = getattr(nested, attr, None)
                if val:
                    return str(val)
            layers = getattr(nested, "MaterialLayers", None) or ()
            if layers:
                names = [
                    str(getattr(layer.Material, "Name", ""))
                    for layer in layers
                    if getattr(layer, "Material", None) is not None
                    and getattr(layer.Material, "Name", None)
                ]
                if names:
                    return " + ".join(names)
    constituents = getattr(material, "MaterialConstituents", None) or ()
    if constituents:
        names = [
            str(getattr(c.Material, "Name", ""))
            for c in constituents
            if getattr(c, "Material", None) is not None and getattr(c.Material, "Name", None)
        ]
        if names:
            return " + ".join(names)
    materials = getattr(material, "Materials", None) or ()
    if materials:
        names = [str(getattr(m, "Name", "")) for m in materials if getattr(m, "Name", None)]
        if names:
            return " + ".join(names)
    return None


def extract_takeoff_records_from_ifc(
    ifc_path: Path,
    *,
    include_spaces: bool = True,
    include_assemblies: bool = False,
    tracked_properties: Sequence[str] | None = None,
) -> tuple[TakeoffElementRecord, ...]:
    """Read IFC elements through ``open_ifc_session`` with Decimal SI unit scaling."""

    if not ifc_path.is_file():
        raise FileNotFoundError(ifc_path)

    from ifcopenshell.util.element import get_container, get_material, get_psets, get_type

    records: list[TakeoffElementRecord] = []
    with open_ifc_session(ifc_path) as session:
        model = session.model
        length_scale = _scale_decimal(model, "LENGTHUNIT")
        area_scale = _scale_decimal(model, "AREAUNIT")
        volume_scale = _scale_decimal(model, "VOLUMEUNIT")
        candidates: list[Any] = list(model.by_type("IfcElement"))
        if include_spaces:
            try:
                candidates.extend(model.by_type("IfcSpace"))
            except RuntimeError:
                pass
        for element in candidates:
            if any(element.is_a(cls_name) for cls_name in _SKIP_CLASSES):
                continue
            if not include_assemblies and _is_decomposed_aggregate(element):
                continue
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
            net_area = _scaled_decimal_value(
                _first_scalar(psets, _NET_AREA_KEYS, prefer_qto=True), area_scale
            )
            gross_area = _scaled_decimal_value(
                _first_scalar(psets, _GROSS_AREA_KEYS, prefer_qto=True), area_scale
            )
            net_volume = _scaled_decimal_value(
                _first_scalar(psets, _NET_VOLUME_KEYS, prefer_qto=True), volume_scale
            )
            length = _scaled_decimal_value(
                _first_scalar(psets, _LENGTH_KEYS, prefer_qto=True), length_scale
            )
            material_name = _extract_material_name(element, get_material)
            extra_props: dict[str, Any] = {}
            for prop in tracked_properties or ():
                if prop in {
                    "material",
                    "fire_rating",
                    "load_bearing",
                    "is_external",
                    "storey_name",
                    "object_type",
                }:
                    continue
                val = _first_scalar(psets, (prop,))
                if val is not None:
                    extra_props[prop] = val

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
                    extra_properties=extra_props,
                )
            )
    return tuple(records)


def run_ifc_information_takeoff(
    ifc_path: Path,
    *,
    group_by: Sequence[str] | None = None,
    tracked_properties: Sequence[str] | None = None,
    include_spaces: bool = True,
    include_assemblies: bool = False,
    model_name: str | None = None,
) -> InformationTakeoffResult:
    """Extract elements and compute a deterministic Decimal ITO matrix."""

    tracked = tuple(tracked_properties) if tracked_properties else DEFAULT_TRACKED_PROPERTIES
    records = extract_takeoff_records_from_ifc(
        ifc_path,
        include_spaces=include_spaces,
        include_assemblies=include_assemblies,
        tracked_properties=tracked,
    )
    return build_information_takeoff(
        records,
        group_by=tuple(group_by) if group_by else DEFAULT_GROUP_BY,
        tracked_properties=tracked,
        model_name=model_name or ifc_path.name,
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
