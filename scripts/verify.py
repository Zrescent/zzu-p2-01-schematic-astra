"""Reopen deliverables and verify structure, geometry, exports, and preservation."""
from __future__ import annotations

import copy
import hashlib
import json
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from layout import paths_cross, rect_intersects
from model import DIRECTED_TYPES

REQUIRED_LAYERS = {"layer-background", "layer-groups", "layer-relations", "layer-entities", "layer-legend"}
GEOMETRY_KEYS = ("x", "y", "w", "h")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(65536), b""):
            digest.update(block)
    return digest.hexdigest()


def file_record(path: Path, root: Path) -> dict[str, Any]:
    return {"path": str(path.relative_to(root)).replace("\\", "/"), "bytes": path.stat().st_size, "sha256": sha256(path)}


def _inside(inner: dict[str, float], outer: dict[str, float], tolerance: float = 0.1) -> bool:
    return inner["x"] >= outer["x"] - tolerance and inner["y"] >= outer["y"] - tolerance and inner["x"] + inner["w"] <= outer["x"] + outer["w"] + tolerance and inner["y"] + inner["h"] <= outer["y"] + outer["h"] + tolerance


def _point_segment_distance(point: tuple[float, float], a: list[float], b: list[float]) -> float:
    px, py = point
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    if dx == 0 and dy == 0:
        return ((px - ax) ** 2 + (py - ay) ** 2) ** 0.5
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return ((px - ax - t * dx) ** 2 + (py - ay - t * dy) ** 2) ** 0.5


def _on_boundary(point: list[float], box: dict[str, Any], tolerance: float = 0.6) -> bool:
    x, y = point
    within_x = box["x"] - tolerance <= x <= box["x"] + box["w"] + tolerance
    within_y = box["y"] - tolerance <= y <= box["y"] + box["h"] + tolerance
    near_vertical = abs(x - box["x"]) <= tolerance or abs(x - box["x"] - box["w"]) <= tolerance
    near_horizontal = abs(y - box["y"]) <= tolerance or abs(y - box["y"] - box["h"]) <= tolerance
    return (within_y and near_vertical) or (within_x and near_horizontal)


def _element_map(root: ET.Element) -> dict[str, ET.Element]:
    return {element.attrib["id"]: element for element in root.iter() if element.get("id")}


def verify_svg_and_geometry(model: dict[str, Any], layout: dict[str, Any], svg_path: Path) -> dict[str, Any]:
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    try:
        tree = ET.parse(svg_path)
        root = tree.getroot()
    except (OSError, ET.ParseError) as exc:
        return {"passed": False, "errors": [{"code": "SVG_PARSE", "message": str(exc)}], "warnings": []}
    elements = _element_map(root)
    duplicate_count = len([element for element in root.iter() if element.get("id")]) - len(elements)
    if duplicate_count:
        errors.append({"code": "DUPLICATE_SVG_ID", "count": duplicate_count})
    missing_layers = sorted(REQUIRED_LAYERS - set(elements))
    if missing_layers:
        errors.append({"code": "MISSING_LAYERS", "ids": missing_layers})
    raster_nodes = [element for element in root.iter() if element.tag.rsplit("}", 1)[-1] == "image"]
    if raster_nodes:
        errors.append({"code": "RASTER_EMBEDDED", "count": len(raster_nodes)})
    expected_ids = [f"entity-{item['id']}" for item in model["entities"]]
    expected_ids += [f"group-{item['id']}" for item in model["groups"]]
    expected_ids += [f"relation-{item['id']}" for item in model["relations"]]
    expected_ids += [item["id"] for item in layout["legend"]]
    expected_ids += [f"panel-{item['id']}" for item in model["groups"] if item.get("panel")]
    missing = sorted(set(expected_ids) - set(elements))
    if missing:
        errors.append({"code": "MISSING_OBJECT_ID", "ids": missing})
    text_count = len([element for element in root.iter() if element.tag.rsplit("}", 1)[-1] == "text"])
    if text_count < len(model["entities"]):
        errors.append({"code": "TEXT_NOT_EDITABLE", "message": "SVG 文本对象少于实体数"})

    canvas_box = {"x": 0.0, "y": 0.0, "w": float(layout["canvas"]["width"]), "h": float(layout["canvas"]["height"])}
    out_of_bounds = []
    for kind in ("entities", "groups"):
        for oid, box in layout[kind].items():
            if not _inside(box, canvas_box):
                out_of_bounds.append({"kind": kind, "id": oid})
    for rid, route in layout["relations"].items():
        box = route.get("label_box")
        if box and not _inside(box, canvas_box):
            out_of_bounds.append({"kind": "relation_label", "id": rid})
        if any(not (0 <= point[0] <= canvas_box["w"] and 0 <= point[1] <= canvas_box["h"]) for point in route["points"]):
            out_of_bounds.append({"kind": "relation_path", "id": rid})
    if not _inside(layout["legend_box"], canvas_box):
        out_of_bounds.append({"kind": "legend", "id": "legend"})
    if out_of_bounds:
        errors.append({"code": "OUT_OF_BOUNDS", "objects": out_of_bounds})

    containment_errors = []
    group_defs = {item["id"]: item for item in model["groups"]}
    for entity in model["entities"]:
        gid = entity.get("group")
        if gid and not _inside(layout["entities"][entity["id"]], layout["groups"][gid]):
            containment_errors.append({"entity": entity["id"], "group": gid})
    for group in model["groups"]:
        parent = group.get("parent")
        if parent and not _inside(layout["groups"][group["id"]], layout["groups"][parent]):
            containment_errors.append({"group": group["id"], "parent": parent})
    if containment_errors:
        errors.append({"code": "OUTSIDE_GROUP", "objects": containment_errors})

    overlaps = []
    entities = list(layout["entities"].values())
    for index, first in enumerate(entities):
        for second in entities[index + 1:]:
            if rect_intersects(first, second, 1.0):
                overlaps.append([first["id"], second["id"]])
    if overlaps:
        errors.append({"code": "ENTITY_OVERLAP", "pairs": overlaps})

    arrow_errors = []
    for relation in model["relations"]:
        rid = relation["id"]
        item = elements.get(f"relation-{rid}")
        if item is None:
            continue
        if relation["type"] == "contains":
            if item.get("data-rendered-as") != "group_boundary":
                arrow_errors.append({"id": rid, "message": "contains 未使用分组边界"})
            continue
        edge = elements.get(f"relation-{rid}-edge")
        if edge is None:
            arrow_errors.append({"id": rid, "message": "缺少关系路径"})
            continue
        marker = edge.get("marker-end")
        if relation["type"] in DIRECTED_TYPES and marker != f"url(#arrow-{relation['type']})":
            arrow_errors.append({"id": rid, "message": "有向关系缺少匹配箭头"})
        if relation["type"] == "parallel" and marker:
            arrow_errors.append({"id": rid, "message": "并列关系不应带箭头"})
        points = layout["relations"][rid]["points"]
        if not points or not _on_boundary(points[0], layout["entities"][relation["source"]]) or not _on_boundary(points[-1], layout["entities"][relation["target"]]):
            arrow_errors.append({"id": rid, "message": "路径端点未连接 source/target 边界"})
        if edge.get("data-source") != relation["source"] or edge.get("data-target") != relation["target"]:
            arrow_errors.append({"id": rid, "message": "SVG 方向属性与模型不一致"})
    if arrow_errors:
        errors.append({"code": "ARROW_DIRECTION", "objects": arrow_errors})

    crossings = []
    visible = [item for item in model["relations"] if item["type"] != "contains"]
    for index, first in enumerate(visible):
        for second in visible[index + 1:]:
            if len({first["source"], first["target"], second["source"], second["target"]}) < 4:
                continue
            if paths_cross(layout["relations"][first["id"]]["points"], layout["relations"][second["id"]]["points"]):
                crossings.append([first["id"], second["id"]])
    if crossings:
        errors.append({"code": "EDGE_CROSSING", "pairs": crossings})

    label_collisions = []
    detached_labels = []
    headers = [{"id": f"group-{gid}-header", "x": box["x"], "y": box["y"], "w": box["w"], "h": 34.0} for gid, box in layout["groups"].items()]
    obstacles = [{"id": f"entity-{box['id']}", **{key: box[key] for key in GEOMETRY_KEYS}} for box in entities] + headers
    label_boxes = []
    for rid, route in layout["relations"].items():
        box = route.get("label_box")
        if not box:
            continue
        label_boxes.append({"id": rid, **box})
        center = (box["x"] + box["w"] / 2, box["y"] + box["h"] / 2)
        points = route["points"]
        distance = min((_point_segment_distance(center, points[index], points[index + 1]) for index in range(len(points) - 1)), default=0.0)
        if distance > 100.0:
            detached_labels.append({"relation": rid, "center_distance_px": round(distance, 2), "threshold_px": 100.0})
        for obstacle in obstacles:
            if rect_intersects(box, obstacle, 2.0):
                label_collisions.append({"relation": rid, "obstacle": obstacle["id"]})
    for index, first in enumerate(label_boxes):
        for second in label_boxes[index + 1:]:
            if rect_intersects(first, second, 2.0):
                label_collisions.append({"relation": first["id"], "obstacle": second["id"]})
    if label_collisions:
        errors.append({"code": "LABEL_COLLISION", "objects": label_collisions})
    if detached_labels:
        errors.append({"code": "LABEL_DETACHED", "objects": detached_labels})

    overflow = []
    for kind in ("entities", "groups"):
        for oid, box in layout[kind].items():
            if box.get("label_overflow") or box.get("unit_overflow"):
                overflow.append({"kind": kind, "id": oid})
    for entry in layout["legend"]:
        if entry.get("label_overflow"):
            overflow.append({"kind": "legend", "id": entry["id"]})
    for rid, route in layout["relations"].items():
        if route.get("label_overflow"):
            overflow.append({"kind": "relation", "id": rid})
    if overflow:
        errors.append({"code": "TEXT_OVERFLOW", "objects": overflow})

    preview_width = min(960, int(canvas_box["w"]))
    scale = preview_width / canvas_box["w"]
    font_sizes = [box["font_size"] for box in layout["entities"].values()]
    font_sizes += [box["font_size"] for box in layout["groups"].values()]
    font_sizes += [12.5] * len([route for route in layout["relations"].values() if route.get("label_box")])
    font_sizes += [12.0] * len([box for box in layout["entities"].values() if box.get("unit_lines")])
    minimum_font = min(font_sizes or [12.5])
    effective_font = minimum_font * scale
    small_size = {"preview_width_px": preview_width, "minimum_font_svg_px": round(minimum_font, 2), "effective_font_px": round(effective_font, 2), "threshold_px": 8.0, "passed": effective_font >= 8.0}
    if not small_size["passed"]:
        errors.append({"code": "SMALL_SIZE_READABILITY", **small_size})

    return {
        "passed": not errors,
        "svg": {"bytes": svg_path.stat().st_size, "sha256": sha256(svg_path), "unique_ids": len(elements), "text_elements": text_count, "required_layers": sorted(REQUIRED_LAYERS), "raster_images": len(raster_nodes)},
        "geometry": {"out_of_bounds": out_of_bounds, "outside_group": containment_errors, "entity_overlaps": overlaps, "edge_crossings": crossings, "label_collisions": label_collisions, "detached_labels": detached_labels, "text_overflow": overflow},
        "arrows": {"checked_relations": len(visible), "errors": arrow_errors},
        "small_size": small_size,
        "errors": errors,
        "warnings": warnings,
    }


def verify_png(path: Path, expected_size: list[int]) -> dict[str, Any]:
    try:
        from PIL import Image
        with Image.open(path) as image:
            image.load()
            actual_size = list(image.size)
            extrema = image.convert("RGB").getextrema()
            nonblank = any(low != high for low, high in extrema)
        passed = actual_size == expected_size and nonblank and path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
        return {"passed": passed, "bytes": path.stat().st_size, "sha256": sha256(path), "actual_size": actual_size, "expected_size": expected_size, "nonblank": nonblank, "format": "PNG"}
    except Exception as exc:
        return {"passed": False, "error": str(exc)}


def verify_pdf(path: Path) -> dict[str, Any]:
    try:
        import pymupdf as fitz
        document = fitz.open(path)
        pages = len(document)
        text_characters = sum(len(page.get_text()) for page in document)
        rect = document[0].rect if pages else None
        document.close()
        passed = pages == 1 and path.read_bytes()[:5] == b"%PDF-" and text_characters > 0
        return {"passed": passed, "bytes": path.stat().st_size, "sha256": sha256(path), "pages": pages, "text_characters": text_characters, "page_size_pt": [rect.width, rect.height] if rect else None, "format": "PDF"}
    except Exception as exc:
        return {"passed": False, "error": str(exc)}


def verify_preservation(before_model: dict[str, Any], after_model: dict[str, Any], before_layout: dict[str, Any], after_layout: dict[str, Any], before_svg: Path, after_svg: Path) -> dict[str, Any]:
    errors = []
    layout_changes = []
    markup_changes = []
    before_elements = _element_map(ET.parse(before_svg).getroot())
    after_elements = _element_map(ET.parse(after_svg).getroot())
    for collection, prefix in (("entities", "entity"), ("groups", "group"), ("relations", "relation")):
        before = {item["id"]: item for item in before_model[collection]}
        after = {item["id"]: item for item in after_model[collection]}
        for oid in sorted(set(before) & set(after)):
            if before[oid] != after[oid]:
                continue
            if collection in {"entities", "groups"}:
                old_box, new_box = before_layout[collection][oid], after_layout[collection][oid]
                if any(old_box[key] != new_box[key] for key in GEOMETRY_KEYS):
                    layout_changes.append(f"{prefix}-{oid}")
            old_element, new_element = before_elements.get(f"{prefix}-{oid}"), after_elements.get(f"{prefix}-{oid}")
            if old_element is None or new_element is None or ET.tostring(old_element) != ET.tostring(new_element):
                markup_changes.append(f"{prefix}-{oid}")
    if layout_changes:
        errors.append({"code": "UNCHANGED_OBJECT_MOVED", "ids": layout_changes})
    if markup_changes:
        errors.append({"code": "UNCHANGED_LAYER_CHANGED", "ids": markup_changes})
    return {"passed": not errors, "unchanged_objects_checked": True, "unexpected_layout_changes": layout_changes, "unexpected_svg_changes": markup_changes, "errors": errors}
