"""Layered SVG rendering and real PNG/PDF export."""
from __future__ import annotations

import json
import math
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from layout import relation_text
from model import DIRECTED_TYPES, dump_json

RELATION_COLORS = {
    "sequence": "#3568B8",
    "upstream": "#16847A",
    "downstream": "#0E7490",
    "inhibition": "#B32652",
    "activation": "#007764",
    "causal": "#C85A2A",
    "parallel": "#6E7591",
    "contains": "#9AA3B2",
}
ENTITY_COLORS = {
    "input": ("#EAF2FF", "#4D77B9"),
    "process": ("#F4F6FA", "#667085"),
    "state": ("#F2ECFA", "#8064A2"),
    "output": ("#E9F7F1", "#3A8A6D"),
    "actor": ("#FFF3E4", "#B7791F"),
    "evidence": ("#FFF8D9", "#9B8A32"),
    "other": ("#F4F6FA", "#667085"),
}


def _el(parent: ET.Element, tag: str, attrs: dict[str, Any] | None = None, text: str | None = None) -> ET.Element:
    element = ET.SubElement(parent, tag, {key: str(value) for key, value in (attrs or {}).items()})
    if text is not None:
        element.text = text
    return element


def _prov(sources: list[dict[str, Any]]) -> str:
    return " | ".join(item["locator"] for item in sources)


def _text(parent: ET.Element, x: float, y: float, lines: list[str], font_size: float, css_class: str, line_height: float = 18.0, anchor: str = "middle") -> ET.Element:
    text = _el(parent, "text", {"x": round(x, 2), "y": round(y, 2), "class": css_class, "font-size": font_size, "text-anchor": anchor})
    for index, line in enumerate(lines):
        _el(text, "tspan", {"x": round(x, 2), "dy": 0 if index == 0 else line_height}, line)
    return text


def _group_depth(group: dict[str, Any], groups: dict[str, dict[str, Any]]) -> int:
    depth, parent = 0, group.get("parent")
    while parent:
        depth += 1
        parent = groups[parent].get("parent")
    return depth


def render_svg(model: dict[str, Any], layout: dict[str, Any], svg_path: Path) -> None:
    width, height = layout["canvas"]["width"], layout["canvas"]["height"]
    root = ET.Element("svg", {
        "xmlns": "http://www.w3.org/2000/svg",
        "width": str(width),
        "height": str(height),
        "viewBox": f"0 0 {width} {height}",
        "role": "img",
        "aria-labelledby": "svg-title svg-description",
        "data-schema-version": model["schema_version"],
    })
    _el(root, "title", {"id": "svg-title"}, model["title"])
    _el(root, "desc", {"id": "svg-description"}, "分层可编辑科研关系示意图；实体、关系、分组和图例使用稳定 ID。")
    metadata = _el(root, "metadata", {"id": "model-metadata"})
    metadata.text = json.dumps({"title": model["title"], "schema_version": model["schema_version"], "units": "模型与 CSV 保留原始单位；坐标单位为 px"}, ensure_ascii=False)
    style = _el(root, "style")
    style.text = """
      .title { font: 700 26px 'Noto Sans SC','Noto Sans CJK SC','Microsoft YaHei','SimHei',sans-serif; fill: #17233B; }
      .subtitle { font: 400 12.5px 'Noto Sans SC','Noto Sans CJK SC','Microsoft YaHei','SimHei',sans-serif; fill: #667085; }
      .group-box { fill: #FAFBFD; stroke: #B9C2D0; stroke-width: 1.3; rx: 12; }
      .group-box.nested { fill: #FFFFFF; stroke-dasharray: 5 4; }
      .group-label { font-family: 'Noto Sans SC','Noto Sans CJK SC','Microsoft YaHei','SimHei',sans-serif; font-weight: 700; fill: #344054; }
      .entity-label { font-family: 'Noto Sans SC','Noto Sans CJK SC','Microsoft YaHei','SimHei',sans-serif; font-weight: 600; fill: #1D2939; }
      .entity-unit { font-family: 'Noto Sans SC','Noto Sans CJK SC','Microsoft YaHei','SimHei',sans-serif; font-weight: 400; fill: #667085; }
      .relation-label { font-family: 'Noto Sans SC','Noto Sans CJK SC','Microsoft YaHei','SimHei',sans-serif; font-weight: 500; fill: #344054; }
      .legend-title { font: 700 15px 'Noto Sans SC','Noto Sans CJK SC','Microsoft YaHei','SimHei',sans-serif; fill: #344054; }
      .legend-label { font: 400 12.5px 'Noto Sans SC','Noto Sans CJK SC','Microsoft YaHei','SimHei',sans-serif; fill: #475467; }
      .relation-edge { fill: none; stroke-width: 2.1; stroke-linecap: round; stroke-linejoin: round; }
      .panel-label text { fill: #FFFFFF; font-weight: 700; }
      .entity-box { stroke-width: 1.5; rx: 10; }
    """
    defs = _el(root, "defs", {"id": "shared-markers"})
    for rtype in sorted(DIRECTED_TYPES):
        color = RELATION_COLORS[rtype]
        marker = _el(defs, "marker", {
            "id": f"arrow-{rtype}", "markerWidth": 10, "markerHeight": 8,
            "refX": 9, "refY": 4, "orient": "auto", "markerUnits": "strokeWidth",
        })
        _el(marker, "path", {"d": "M 6 0 H 8 V 8 H 6 Z" if rtype == "inhibition" else "M 0 0 L 10 4 L 0 8 z", "fill": color})

    background = _el(root, "g", {"id": "layer-background", "data-layer": "background"})
    _el(background, "rect", {"x": 0, "y": 0, "width": width, "height": height, "fill": "#FFFFFF"})
    _el(background, "rect", {"x": 0, "y": 0, "width": width, "height": 72, "fill": "#F6F8FC"})
    _text(root, 42, 43, [model["title"]], 26, "title", anchor="start")
    _text(root, 42, 65, ["来源可追溯 · 方向与单位按原稿保留"], 12.5, "subtitle", anchor="start")

    groups_layer = _el(root, "g", {"id": "layer-groups", "data-layer": "groups"})
    group_defs = {item["id"]: item for item in model["groups"]}
    for group in sorted(model["groups"], key=lambda item: _group_depth(item, group_defs)):
        gid = group["id"]
        box = layout["groups"][gid]
        depth = _group_depth(group, group_defs)
        item = _el(groups_layer, "g", {
            "id": f"group-{gid}", "class": "object group", "data-object-id": gid,
            "data-parent": group.get("parent") or "", "data-sources": _prov(group["sources"]),
        })
        _el(item, "title", text=f"{group['label']}；{_prov(group['sources'])}")
        _el(item, "rect", {
            "id": f"group-{gid}-boundary", "x": box["x"], "y": box["y"], "width": box["w"], "height": box["h"],
            "class": f"group-box{' nested' if depth else ''}",
        })
        label_x = box["x"] + 16
        if group.get("panel"):
            panel = _el(item, "g", {"id": f"panel-{gid}", "class": "object panel-label", "data-group": gid})
            _el(panel, "rect", {"x": box["x"] + 12, "y": box["y"] + 8, "width": 28, "height": 22, "rx": 5, "fill": "#344054"})
            _text(panel, box["x"] + 26, box["y"] + 24, [group["panel"]], 12.5, "legend-label", anchor="middle").set("fill", "#FFFFFF")
            label_x = box["x"] + 48
        _text(item, label_x, box["y"] + 24, box["label_lines"], box["font_size"], "group-label", anchor="start")

    relations_layer = _el(root, "g", {"id": "layer-relations", "data-layer": "relations"})
    for relation in model["relations"]:
        rid, rtype = relation["id"], relation["type"]
        route = layout["relations"][rid]
        color = RELATION_COLORS[rtype]
        item = _el(relations_layer, "g", {
            "id": f"relation-{rid}", "class": "object relation", "data-object-id": rid,
            "data-source": relation["source"], "data-target": relation["target"], "data-type": rtype,
            "data-direction": relation["direction"], "data-unit": relation.get("unit", ""),
            "data-weight": relation.get("weight", 1.0), "data-sources": _prov(relation["sources"]),
            "data-rendered-as": route["rendered_as"],
        })
        _el(item, "title", text=f"{relation.get('label') or rtype}；{_prov(relation['sources'])}")
        if rtype == "contains":
            _el(item, "desc", text=f"包含关系由分组 {relation['source']} 的边界表达，目标为 {relation['target']}。")
            continue
        points = route["points"]
        path_data = "M " + " L ".join(f"{point[0]} {point[1]}" for point in points)
        attrs = {
            "id": f"relation-{rid}-edge", "class": "relation-edge", "d": path_data,
            "stroke": color, "data-source": relation["source"], "data-target": relation["target"],
        }
        if rtype in DIRECTED_TYPES:
            attrs["marker-end"] = f"url(#arrow-{rtype})"
        else:
            attrs["stroke-dasharray"] = "7 5"
        _el(item, "path", attrs)
        if route["label_box"]:
            box = route["label_box"]
            _el(item, "rect", {
                "id": f"relation-{rid}-label-bg", "x": box["x"], "y": box["y"],
                "width": box["w"], "height": box["h"], "rx": 5, "fill": "#FFFFFF", "fill-opacity": 0.96,
                "stroke": color, "stroke-opacity": 0.25, "stroke-width": 0.8,
            })
            start_y = box["y"] + 17
            _text(item, box["x"] + box["w"] / 2, start_y, route["label_lines"], 12.5, "relation-label", line_height=16)

    entities_layer = _el(root, "g", {"id": "layer-entities", "data-layer": "entities"})
    for entity in model["entities"]:
        eid = entity["id"]
        box = layout["entities"][eid]
        fill, stroke = ENTITY_COLORS.get(entity.get("kind", "process"), ENTITY_COLORS["other"])
        item = _el(entities_layer, "g", {
            "id": f"entity-{eid}", "class": "object entity", "data-object-id": eid,
            "data-kind": entity.get("kind", "process"), "data-group": entity.get("group") or "",
            "data-scale": entity.get("scale", 1.0), "data-unit": entity.get("unit", ""),
            "data-sources": _prov(entity["sources"]),
        })
        _el(item, "title", text=f"{entity['label']}；{_prov(entity['sources'])}")
        _el(item, "rect", {
            "id": f"entity-{eid}-box", "x": box["x"], "y": box["y"], "width": box["w"], "height": box["h"],
            "class": "entity-box", "fill": fill, "stroke": stroke,
        })
        lines = box["label_lines"]
        start_y = box["y"] + box["h"] / 2 - (len(lines) - 1) * 9 + (4 if not box["unit_lines"] else -5)
        _text(item, box["x"] + box["w"] / 2, start_y, lines, box["font_size"], "entity-label")
        if box["unit_lines"]:
            _text(item, box["x"] + box["w"] / 2, start_y + len(lines) * 18 + 1, box["unit_lines"], 12.0, "entity-unit", line_height=15)

    legend_layer = _el(root, "g", {"id": "layer-legend", "data-layer": "legend"})
    legend_box = layout["legend_box"]
    _el(legend_layer, "rect", {
        "x": legend_box["x"], "y": legend_box["y"], "width": legend_box["w"], "height": legend_box["h"],
        "rx": 12, "fill": "#FAFBFD", "stroke": "#D0D5DD", "stroke-width": 1.2,
    })
    _text(legend_layer, legend_box["x"] + 18, legend_box["y"] + 29, ["图例 Legend"], 15, "legend-title", anchor="start")
    for index, entry in enumerate(layout["legend"]):
        y = legend_box["y"] + 54 + index * 38
        item = _el(legend_layer, "g", {
            "id": entry["id"], "class": "object legend-entry", "data-kind": entry["kind"], "data-ref": entry["ref"],
        })
        if entry["kind"] == "relation":
            rtype = entry["ref"]
            if rtype == "contains":
                _el(item, "rect", {"x": legend_box["x"] + 16, "y": y - 10, "width": 32, "height": 19, "rx": 4, "fill": "none", "stroke": RELATION_COLORS[rtype], "stroke-dasharray": "4 3"})
            else:
                attrs = {"x1": legend_box["x"] + 16, "y1": y, "x2": legend_box["x"] + 49, "y2": y, "stroke": RELATION_COLORS[rtype], "stroke-width": 2.1}
                if rtype in DIRECTED_TYPES:
                    attrs["marker-end"] = f"url(#arrow-{rtype})"
                else:
                    attrs["stroke-dasharray"] = "6 4"
                _el(item, "line", attrs)
        else:
            fill, stroke = ENTITY_COLORS.get(entry["ref"], ENTITY_COLORS["other"])
            _el(item, "rect", {"x": legend_box["x"] + 16, "y": y - 11, "width": 32, "height": 20, "rx": 5, "fill": fill, "stroke": stroke})
        _text(item, legend_box["x"] + 60, y + 4, entry.get("label_lines", [entry["label"]]), 12.5, "legend-label", anchor="start")

    ET.indent(root, space="  ")
    svg_path.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(root).write(svg_path, encoding="utf-8", xml_declaration=True, short_empty_elements=True)


def export_all(svg_path: Path, png_path: Path, pdf_path: Path, width: int, height: int, scale: int = 2) -> dict[str, Any]:
    try:
        import cairosvg
    except ImportError as exc:
        raise RuntimeError("cairosvg 未安装；请安装 requirements.txt") from exc
    png_path.parent.mkdir(parents=True, exist_ok=True)
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    data = svg_path.read_bytes()
    cairosvg.svg2png(bytestring=data, write_to=str(png_path), output_width=width * scale, output_height=height * scale)
    cairosvg.svg2pdf(bytestring=data, write_to=str(pdf_path))
    return {"renderer": f"CairoSVG {cairosvg.__version__}", "png_scale": scale, "png_expected_size": [width * scale, height * scale], "pdf_source": svg_path.name}
