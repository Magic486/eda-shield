"""Interpret source objects, the complete JLCEDA netlist and the tab-separated BOM.

A frozen local snapshot is compared to the reopened copy, including unrelated parts.
"""

from __future__ import annotations

import csv
import io
import re
from copy import deepcopy

from .common import require
from .domain import RESISTOR, validate_board
from .project import PUBLIC_LIBRARY
from .review import expected_board

# Only these material-specific properties may follow the pre-approved local template.
MATERIAL_FIELDS = frozenset(
    (
        "Device",
        "Symbol",
        "DeviceName",
        "Description",
        "Datasheet",
        "Supplier Part",
        "Manufacturer Part",
        "Value",
        "LCSC Part Name",
        "Manufacturer",
        "Supplier",
        "JLCPCB Part Class",
        "Type",
        "Tolerance",
        "Power(Watts)",
        "Voltage-Supply(Max)",
        "Overload Voltage (Max)",
        "Temperature Coefficient",
        "Operating Temperature",
        "Operating Temperature Range",
    )
)


def unpack_bom(text):
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")), delimiter="\t", strict=True)
    required = {
        "Designator",
        "Quantity",
        "Value",
        "Supplier Part",
        "Manufacturer Part",
        "Footprint",
    }
    columns = reader.fieldnames or []
    require(
        required <= set(columns) and len(set(columns)) == len(columns), "BOM", "无法识别物料表列。"
    )
    result = {}
    for row in reader:
        require(None not in row and None not in row.values(), "BOM", "物料表行长度异常。")
        refs = [r.strip() for r in row.pop("Designator").split(",")]
        row.pop("No.", None)
        require(str(len(refs)) == row.pop("Quantity"), "BOM_COUNT", "物料表数量与位号不符。")
        for ref in refs:
            require(ref and ref not in result, "BOM_DUPLICATE", "物料表中位号缺失或重复。")
            result[ref] = dict(row)
    return result


def normalize(raw):
    # Project IDs are created for the temporary folder. Retain design rules and net IDs.
    net = deepcopy(raw["net"])
    net.pop("projectId", None)
    parts = deepcopy(raw["parts"])
    for part in parts.values():
        part["pins"].sort(key=lambda p: (p["pinNumber"], p["pinId"]))
    return {"parts": parts, "net": net, "bom": unpack_bom(raw["bom"])}


def board_from(snapshot, page, revision):
    bom, source = snapshot["bom"], snapshot["parts"]
    components = snapshot["net"]["components"]
    require(
        set(page.refs) == set(source)
        and bom.keys() <= source.keys()
        and len(components) == len(source),
        "COVERAGE",
        "源对象、物料表、图页与网表未能完整对应。",
    )
    board = {"name": page.manifest.stem, "revision": revision, "parts": {}}
    for uid, entry in components.items():
        props = entry["props"]
        ref = props["Designator"]
        require(
            ref in source and ref not in board["parts"] and uid == props["Unique ID"],
            "IDENTITY",
            "网表位号缺失、重复或标识不符。",
        )
        src = source[ref]
        fields = src["properties"]
        require(
            src["primitiveId"] == page.refs[ref]
            and src["designator"] == ref
            and fields["Designator"] == ref
            and fields["Unique ID"] == uid,
            "IDENTITY",
            f"{ref} 的源对象与网表身份不一致。",
        )
        pins = {}
        for pin in entry["pinInfoMap"].values():
            number = pin["number"]
            require(number not in pins, "PIN", f"{ref} 引脚号重复。")
            pins[number] = pin["net"]
        require(
            sorted(pins) == sorted(p["pinNumber"] for p in src["pins"]),
            "PIN",
            f"{ref} 的源引脚号与网表不一致。",
        )
        # The editor omits e.g. test pads that explicitly opt out of the BOM.
        # Keep every pin for protection, but never offer such parts for editing.
        flag = fields.get("Add into BOM")
        require(
            flag in (None, "yes", "no")
            and flag == props.get("Add into BOM")
            and (ref in bom) == (flag != "no"),
            "COVERAGE",
            f"{ref} 源对象、网表的物料表标志与实际收录情况不符。",
        )
        excluded = flag == "no"
        is_r = not excluded and bool(RESISTOR.fullmatch(ref)) and set(pins) == {"1", "2"}
        for key in ("Value", "Supplier Part", "Manufacturer Part"):
            require(
                (props.get(key) or "") == ((fields.get(key) or "") if excluded else bom[ref][key]),
                "BOM_SOURCE",
                f"{ref} 的网表与物料表不一致。",
            )
        if is_r:
            for key in (
                "Value",
                "Supplier Part",
                "Manufacturer Part",
                "Device",
                "Footprint",
                "Symbol",
            ):
                require(
                    props.get(key) and props[key] == fields.get(key),
                    "SOURCE_FIELDS",
                    f"{ref} 的源属性与网表不一致或缺失。",
                )
            require(
                props.get("FootprintName") == bom[ref]["Footprint"],
                "FOOTPRINT",
                f"{ref} 的封装名称不一致。",
            )
        board["parts"][ref] = {
            "id": page.refs[ref],
            "kind": "excluded" if excluded else "resistor" if is_r else "other",
            "pins": pins,
            "value": props.get("Value") or "",
            "sku": props.get("Supplier Part") or "",
            "mpn": props.get("Manufacturer Part") or "",
            "package": props.get("Footprint") or "",
        }
    validate_board(board)
    return board


def compile_operations(snapshot, page, changes):
    ops = []
    for c in changes:
        props = snapshot["parts"][c.ref]["properties"]
        op = {
            "ref": c.ref,
            "op": c.op,
            "value": props["Value"],
            "sku": props["Supplier Part"],
            "device": props["Device"],
            "footprint": props["Footprint"],
        }
        if c.op == "renumber":
            op["number"] = c.new
        else:
            require(c.op == "replace", "NATIVE_OP", "专业版仅支持受限换型和改位号。")
            donor = snapshot["parts"][c.template]["properties"]
            name = page.devices.get(donor["Device"])
            require(
                name
                and name == donor["Manufacturer Part"]
                and re.fullmatch(r"[a-zA-Z0-9_.+-]{2,64}", name),
                "LIBRARY",
                "只允许本工程中可确认的官方库模板。",
            )
            op.update(name=name, library=PUBLIC_LIBRARY)
        ops.append(op)
    return ops


def _copy_fields(target, donor):
    for field in MATERIAL_FIELDS:
        target.pop(field, None)
        if field in donor:
            target[field] = donor[field]


def expected_snapshot(original, changes):
    snapshot = deepcopy(original)
    source, net, bom = snapshot["parts"], snapshot["net"]["components"], snapshot["bom"]
    for change in changes:
        ref = change.ref
        part = source[ref]
        props = part["properties"]
        entry = net[props["Unique ID"]]
        if change.op == "renumber":
            new = change.new
            source[new] = source.pop(ref)
            part["designator"] = props["Designator"] = entry["props"]["Designator"] = new
            bom[new] = bom.pop(ref)
        else:
            require(change.op == "replace", "NATIVE_OP", "未知写入类型。")
            template = source[change.template]
            _copy_fields(props, template["properties"])
            _copy_fields(entry["props"], net[template["properties"]["Unique ID"]]["props"])
            part["subPartName"] = template["subPartName"]
            bom[ref] = deepcopy(bom[change.template])
    return snapshot


def compare(task, before, changes, actual, reopened):
    need = expected_board(task, changes)
    predicted = expected_snapshot(before, changes)
    require(need == reopened, "READBACK", "重开后的器件、物料或连接不符合批准计划。")
    for key, code in (("parts", "SOURCE_DIFF"), ("net", "NET_DIFF"), ("bom", "BOM_DIFF")):
        require(
            actual[key] == predicted[key], code, f"重开后的 {key} 与独立预期不一致。未交付副本。"
        )
    return {
        "components": len(reopened["parts"]),
        "pins": sum(len(p["pins"]) for p in reopened["parts"].values()),
        "bom_components": len(actual["bom"]),
        "source_equal_to_plan": True,
        "netlist_equal_to_plan": True,
        "bom_equal_to_plan": True,
    }
