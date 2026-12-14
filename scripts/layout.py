"""Deterministic nested layout, label measurement, and orthogonal edge routing."""
from __future__ import annotations

import copy
import math
import re
import unicodedata
from typing import Any

from model import DIRECTED_TYPES

RELATION_ORDER = ("sequence", "upstream", "downstream", "causal", "inhibition", "activation", "parallel", "contains")
RELATION_LABELS = {
    "sequence": "时序 sequence",
    "upstream": "上游 upstream",
    "downstream": "下游 downstream",
    "inhibition": "抑制 inhibition",
    "activation": "激活 activation",
    "causal": "因果 causal",
    "parallel": "并列 parallel",
    "contains": "包含 contains",
}
ENTITY_LABELS = {
    "input": "输入 input",
    "process": "过程 process",
    "state": "状态 state",
    "output": "输出 output",
    "actor": "主体 actor",
    "evidence": "证据 evidence",
    "other": "其他 other",
}


def char_units(char: str) -> float:
    if char.isspace():
        return 0.35
    return 1.0 if unicodedata.east_asian_width(char) in {"W", "F"} else 0.56


def text_width(text: str, font_size: float) -> float:
    return sum(char_units(char) for char in str(text)) * font_size


def _break_token(token: str, max_width: float, font_size: float) -> list[str]:
    pieces, current = [], ""
    for char in token:
        if current and text_width(current + char, font_size) > max_width:
            pieces.append(current)
            current = char
        else:
            current += char
    if current:
        pieces.append(current)
    return pieces


def wrap_text(text: Any, max_width: float, font_size: float, max_lines: int) -> tuple[list[str], bool]:
    text = str(text or "").strip()
    if not text:
        return [], False
    tokens = re.findall(r"[A-Za-z0-9_./%+\-]+\s*|\s+|.", text, flags=re.DOTALL)
    lines, current = [], ""
    for token in tokens:
        if text_width(token, font_size) > max_width:
            pieces = _break_token(token.strip(), max_width, font_size)
        else:
            pieces = [token]
        for piece in pieces:
            candidate = current + piece
            if current and text_width(candidate.rstrip(), font_size) > max_width:
                lines.append(current.strip())
                current = piece.lstrip()
            else:
                current = candidate
        if len(lines) >= max_lines:
            break
    if len(lines) < max_lines and current.strip():
        lines.append(current.strip())
    consumed = "".join(lines).replace(" ", "")
    overflow = len(lines) > max_lines or len(consumed) < len(text.replace(" ", ""))
    return lines[:max_lines], overflow


def make_legend(model: dict[str, Any]) -> list[dict[str, Any]]:
    entries = []
    present_types = {item["type"] for item in model["relations"]}
    for rtype in RELATION_ORDER:
        if rtype in present_types:
            entries.append({"id": f"legend-relation-{rtype}", "kind": "relation", "ref": rtype, "label": RELATION_LABELS[rtype]})
    for kind in sorted({item.get("kind", "process") for item in model["entities"]}):
        label = ENTITY_LABELS.get(kind, f"{kind} kind")
        entries.append({"id": f"legend-entity-{kind}", "kind": "entity", "ref": kind, "label": label})
    for entry in entries:
        entry["label_lines"], entry["label_overflow"] = wrap_text(entry["label"], 140.0, 12.5, 1)
    return entries


def _entity_geometry(entity: dict[str, Any]) -> dict[str, Any]:
    scale = float(entity.get("scale", 1.0))
    return {"id": entity["id"], "x": 0.0, "y": 0.0, "w": 180.0 * scale, "h": 82.0 * scale}


def build_layout(model: dict[str, Any]) -> dict[str, Any]:
    entity_items = {item["id"]: _entity_geometry(item) for item in model["entities"]}
    group_items = {
        item["id"]: {"id": item["id"], "x": 0.0, "y": 0.0, "w": 0.0, "h": 0.0}
        for item in model["groups"]
    }
    group_defs = {item["id"]: item for item in model["groups"]}
    children: dict[str | None, list[tuple[str, str]]] = {None: []}
    for group in model["groups"]:
        children.setdefault(group["id"], [])
    for group in model["groups"]:
        children.setdefault(group.get("parent"), []).append(("group", group["id"]))
    for entity in model["entities"]:
        children.setdefault(entity.get("group"), []).append(("entity", entity["id"]))

    def grid_metrics(items: list[tuple[str, str]], columns: int, gap_x: float, gap_y: float) -> dict[str, Any]:
        rows = [items[index:index + columns] for index in range(0, len(items), columns)]
        col_widths = [0.0] * columns
        row_heights = [0.0] * len(rows)
        for row_index, row in enumerate(rows):
            for col_index, item in enumerate(row):
                geometry = entity_items[item[1]] if item[0] == "entity" else group_items[item[1]]
                col_widths[col_index] = max(col_widths[col_index], geometry["w"])
                row_heights[row_index] = max(row_heights[row_index], geometry["h"])
        width = sum(col_widths) + gap_x * max(0, columns - 1)
        height = sum(row_heights) + gap_y * max(0, len(rows) - 1)
        return {"rows": rows, "col_widths": col_widths, "row_heights": row_heights, "w": width, "h": height}

    def measure_group(gid: str) -> None:
        group = group_defs[gid]
        for kind, child_id in children.get(gid, []):
            if kind == "group":
                measure_group(child_id)
        items = children.get(gid, [])
        if not items:
            group_items[gid].update({"w": 220.0, "h": 100.0, "grid": grid_metrics([], 1, 28, 52)})
            return
        has_group = any(kind == "group" for kind, _ in items)
        columns = group.get("columns") or min(len(items), 2 if has_group else 3)
        grid = grid_metrics(items, columns, 28.0, 52.0)
        min_width = text_width(group["label"], 16) + 42.0
        group_items[gid].update({
            "w": max(220.0, grid["w"] + 36.0, min_width),
            "h": max(140.0, grid["h"] + 102.0),
            "grid": grid,
        })

    for gid in group_items:
        if group_defs[gid].get("parent") is None:
            measure_group(gid)
    root_items = children.get(None, [])
    root_columns = min(len(root_items), 1 if any(kind == "group" for kind, _ in root_items) else 3) if root_items else 1
    root_grid = grid_metrics(root_items, root_columns, 34.0, 56.0)
    legend = make_legend(model)
    canvas = copy.deepcopy(model["canvas"])
    canvas["width"] = int(math.ceil(max(float(canvas["width"]), 48 + root_grid["w"] + 300 + 42, text_width(model["title"], 26) + 84)))
    canvas["height"] = int(math.ceil(max(float(canvas["height"]), 130 + root_grid["h"] + 42, 116 + len(legend) * 38 + 42)))

    def place_grid(grid: dict[str, Any], x: float, y: float, gap_x: float, gap_y: float) -> None:
        row_y = y
        for row, row_height in zip(grid["rows"], grid["row_heights"]):
            col_x = x
            for col_index, (kind, item_id) in enumerate(row):
                item = entity_items[item_id] if kind == "entity" else group_items[item_id]
                item["x"], item["y"] = col_x, row_y
                if kind == "group":
                    place_group(item_id)
                col_x += grid["col_widths"][col_index] + gap_x
            row_y += row_height + gap_y

    def place_group(gid: str) -> None:
        item = group_items[gid]
        place_grid(item["grid"], item["x"] + 18.0, item["y"] + 78.0, 28.0, 52.0)

    place_grid(root_grid, 48.0, 130.0, 34.0, 56.0)
    for item in group_items.values():
        item.pop("grid", None)
    layout = {
        "layout_version": "1.0",
        "canvas": canvas,
        "entities": {key: {k: v for k, v in value.items()} for key, value in entity_items.items()},
        "groups": group_items,
        "legend": legend,
        "legend_box": {"x": canvas["width"] - 258.0, "y": 100.0, "w": 216.0, "h": max(150.0, 54.0 + len(legend) * 38.0)},
        "relations": {},
    }
    refresh_text(layout, model)
    layout["relations"] = route_relations(model, layout)
    return layout


def refresh_text(layout: dict[str, Any], model: dict[str, Any]) -> None:
    for entity in model["entities"]:
        geometry = layout["entities"][entity["id"]]
        font_size = max(12.5, min(16.0, 14.0 * float(entity.get("scale", 1.0))))
        lines, overflow = wrap_text(entity["label"], geometry["w"] - 20.0, font_size, 3)
        geometry["label_lines"] = lines
        geometry["label_overflow"] = overflow
        geometry["font_size"] = font_size
        unit_lines, unit_overflow = wrap_text(entity.get("unit", ""), geometry["w"] - 20.0, 12.0, 1)
        geometry["unit_lines"] = unit_lines
        geometry["unit_overflow"] = unit_overflow
    for group in model["groups"]:
        geometry = layout["groups"][group["id"]]
        lines, overflow = wrap_text(group["label"], geometry["w"] - 30.0, 16.0, 1)
        geometry["label_lines"] = lines
        geometry["label_overflow"] = overflow
        geometry["font_size"] = 16.0


def reuse_layout(original: dict[str, Any], revised_model: dict[str, Any], changed_relation_ids: set[str] | None = None) -> dict[str, Any]:
    """Keep fixed geometry and unchanged relation routes; refresh only edited relations."""
    layout = copy.deepcopy(original)
    layout["legend"] = make_legend(revised_model)
    refresh_text(layout, revised_model)
    recalculated = route_relations(revised_model, layout)
    changed_relation_ids = changed_relation_ids or set(recalculated)
    layout["relations"] = {
        rid: recalculated[rid] if rid in changed_relation_ids else copy.deepcopy(original["relations"][rid])
        for rid in recalculated
    }
    return layout


def rect_intersects(a: dict[str, float], b: dict[str, float], padding: float = 0.0) -> bool:
    return not (
        a["x"] + a["w"] + padding <= b["x"]
        or b["x"] + b["w"] + padding <= a["x"]
        or a["y"] + a["h"] + padding <= b["y"]
        or b["y"] + b["h"] + padding <= a["y"]
    )


def orientation(a: tuple[float, float], b: tuple[float, float], c: tuple[float, float]) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def on_segment(a: tuple[float, float], b: tuple[float, float], p: tuple[float, float]) -> bool:
    return min(a[0], b[0]) - 1e-6 <= p[0] <= max(a[0], b[0]) + 1e-6 and min(a[1], b[1]) - 1e-6 <= p[1] <= max(a[1], b[1]) + 1e-6


def segments_intersect(a: tuple[float, float], b: tuple[float, float], c: tuple[float, float], d: tuple[float, float]) -> bool:
    o1, o2, o3, o4 = orientation(a, b, c), orientation(a, b, d), orientation(c, d, a), orientation(c, d, b)
    if ((o1 > 1e-6 and o2 < -1e-6) or (o1 < -1e-6 and o2 > 1e-6)) and ((o3 > 1e-6 and o4 < -1e-6) or (o3 < -1e-6 and o4 > 1e-6)):
        return True
    if abs(o1) <= 1e-6 and on_segment(a, b, c):
        return True
    if abs(o2) <= 1e-6 and on_segment(a, b, d):
        return True
    if abs(o3) <= 1e-6 and on_segment(c, d, a):
        return True
    if abs(o4) <= 1e-6 and on_segment(c, d, b):
        return True
    return False


def segment_hits_rect(a: tuple[float, float], b: tuple[float, float], rect: dict[str, float], padding: float = 4.0) -> bool:
    expanded = {"x": rect["x"] - padding, "y": rect["y"] - padding, "w": rect["w"] + 2 * padding, "h": rect["h"] + 2 * padding}
    if expanded["x"] <= a[0] <= expanded["x"] + expanded["w"] and expanded["y"] <= a[1] <= expanded["y"] + expanded["h"]:
        return True
    if expanded["x"] <= b[0] <= expanded["x"] + expanded["w"] and expanded["y"] <= b[1] <= expanded["y"] + expanded["h"]:
        return True
    x, y, w, h = expanded["x"], expanded["y"], expanded["w"], expanded["h"]
    corners = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    return any(segments_intersect(a, b, corners[index], corners[(index + 1) % 4]) for index in range(4))


def paths_cross(first: list[list[float]], second: list[list[float]]) -> bool:
    for index in range(len(first) - 1):
        for other in range(len(second) - 1):
            a, b = tuple(first[index]), tuple(first[index + 1])
            c, d = tuple(second[other]), tuple(second[other + 1])
            if a == b or c == d:
                continue
            # Shared endpoints are not meaningful crossings.
            if len({a, b, c, d}) < 4:
                continue
            if segments_intersect(a, b, c, d):
                return True
    return False


def _base_route(source: dict[str, Any], target: dict[str, Any], offset: float = 0.0) -> list[list[float]]:
    sx, sy = source["x"] + source["w"] / 2, source["y"] + source["h"] / 2
    tx, ty = target["x"] + target["w"] / 2, target["y"] + target["h"] / 2
    if tx > sx and target["x"] >= source["x"] + source["w"] - 4:
        start, end = [source["x"] + source["w"], sy], [target["x"], ty]
        mid = (start[0] + end[0]) / 2 + offset
        return [start, [mid, sy], [mid, ty], end]
    if tx < sx and source["x"] >= target["x"] + target["w"] - 4:
        start, end = [source["x"], sy], [target["x"] + target["w"], ty]
        mid = (start[0] + end[0]) / 2 + offset
        return [start, [mid, sy], [mid, ty], end]
    if ty >= sy:
        start, end = [sx, source["y"] + source["h"]], [tx, target["y"]]
        mid = (start[1] + end[1]) / 2 + offset
        return [start, [sx, mid], [tx, mid], end]
    start, end = [sx, source["y"]], [tx, target["y"] + target["h"]]
    mid = (start[1] + end[1]) / 2 + offset
    return [start, [sx, mid], [tx, mid], end]


def _compress_points(points: list[list[float]]) -> list[list[float]]:
    result = []
    for point in points:
        point = [round(float(point[0]), 2), round(float(point[1]), 2)]
        if not result or point != result[-1]:
            result.append(point)
    if len(result) >= 3:
        compressed = [result[0]]
        for index in range(1, len(result) - 1):
            a, b, c = result[index - 1], result[index], result[index + 1]
            if abs(orientation(tuple(a), tuple(b), tuple(c))) > 1e-6:
                compressed.append(result[index])
        compressed.append(result[-1])
        result = compressed
    return result


def relation_text(relation: dict[str, Any]) -> str:
    label = str(relation.get("label", ""))
    unit = str(relation.get("unit", ""))
    weight = relation.get("weight", 1.0)
    if unit:
        suffix = f"{weight:g} {unit}" if isinstance(weight, (int, float)) else f"{weight} {unit}"
        label = f"{label}（{suffix}）" if label else suffix
    elif weight != 1.0:
        label = f"{label}（×{weight:g}）" if label else f"×{weight:g}"
    return label


def _label_box(points: list[list[float]], text: str, canvas: dict[str, Any], preferred: int = 0, clearance: float = 12.0) -> tuple[dict[str, float] | None, list[str], bool]:
    if not text or len(points) < 2:
        return None, [], False
    lines, overflow = wrap_text(text, 190.0, 12.5, 2)
    width = max([text_width(line, 12.5) for line in lines] + [0.0]) + 14.0
    height = len(lines) * 16.0 + 8.0
    lengths = [math.dist(points[index], points[index + 1]) for index in range(len(points) - 1)]
    segment_index = max(range(len(lengths)), key=lengths.__getitem__)
    a, b = points[segment_index], points[segment_index + 1]
    cx, cy = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    horizontal = abs(a[1] - b[1]) <= abs(a[0] - b[0])
    if horizontal:
        positions = [
            (cx - width / 2, cy - clearance - height),
            (cx - width / 2, cy + clearance),
            (cx + clearance, cy - height / 2),
            (cx - width - clearance, cy - height / 2),
        ]
    else:
        positions = [
            (cx + clearance, cy - height / 2),
            (cx - width - clearance, cy - height / 2),
            (cx - width / 2, cy - clearance - height),
            (cx - width / 2, cy + clearance),
        ]
    x, y = positions[preferred % len(positions)]
    x = min(max(8.0, x), float(canvas["width"]) - width - 8.0)
    y = min(max(76.0, y), float(canvas["height"]) - height - 8.0)
    return {"x": round(x, 2), "y": round(y, 2), "w": round(width, 2), "h": round(height, 2)}, lines, overflow


def route_relations(model: dict[str, Any], layout: dict[str, Any]) -> dict[str, Any]:
    routes: dict[str, Any] = {}
    placed_labels: list[dict[str, float]] = []
    visible_paths: list[list[list[float]]] = []
    entity_boxes = list(layout["entities"].values())
    group_headers = [{"x": box["x"], "y": box["y"], "w": box["w"], "h": 34.0} for box in layout["groups"].values()]
    for relation in model["relations"]:
        rid = relation["id"]
        if relation["type"] == "contains":
            routes[rid] = {"id": rid, "points": [], "label_box": None, "label_lines": [], "label_overflow": False, "rendered_as": "group_boundary"}
            continue
        source = layout["entities"][relation["source"]]
        target = layout["entities"][relation["target"]]
        best = None
        for offset in (0.0, 24.0, -24.0, 48.0, -48.0):
            points = _compress_points(_base_route(source, target, offset))
            score = 0.0
            for box in entity_boxes:
                if box["id"] in {relation["source"], relation["target"]}:
                    continue
                for index in range(len(points) - 1):
                    if segment_hits_rect(tuple(points[index]), tuple(points[index + 1]), box):
                        score += 100.0
            for previous in visible_paths:
                if paths_cross(points, previous):
                    score += 12.0
            score += abs(offset) * 0.02
            if best is None or score < best[0]:
                best = (score, points)
        points = best[1]
        text = relation_text(relation)
        horizontal = abs(points[0][1] - points[-1][1]) < abs(points[0][0] - points[-1][0])
        clearance = max(source["h"], target["h"]) / 2 + 12 if horizontal else 12.0
        best_label = None
        for preference in range(4):
            box, lines, overflow = _label_box(points, text, layout["canvas"], preference, clearance)
            if box is None:
                best_label = (0.0, box, lines, overflow)
                break
            score = 0.0
            for obstacle in entity_boxes + group_headers + placed_labels:
                if rect_intersects(box, obstacle, 3.0):
                    score += 50.0
            if best_label is None or score < best_label[0]:
                best_label = (score, box, lines, overflow)
        _, box, lines, overflow = best_label
        if box:
            placed_labels.append(box)
        visible_paths.append(points)
        routes[rid] = {
            "id": rid,
            "points": points,
            "label_box": box,
            "label_lines": lines,
            "label_overflow": overflow,
            "rendered_as": "tee" if relation["type"] == "inhibition" else "arrow" if relation["type"] in DIRECTED_TYPES else "parallel_line",
        }
    return routes

