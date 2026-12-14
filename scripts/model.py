"""Model validation, provenance normalization, local edits, and edge diffs."""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "1.0"
RELATION_TYPES = {"contains", "parallel", "sequence", "upstream", "downstream", "causal", "inhibition", "activation"}
DIRECTED_TYPES = {"sequence", "upstream", "downstream", "causal", "inhibition", "activation"}
ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,63}$")


class SkillError(Exception):
    def __init__(self, code: str, message: str, details: Any = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details if details is not None else []


def load_json(path: Path) -> Any:
    try:
        with path.open("r", encoding="utf-8-sig") as handle:
            return json.load(handle)
    except FileNotFoundError as exc:
        raise SkillError("INPUT_NOT_FOUND", f"JSON 文件不存在：{path}") from exc
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise SkillError("INPUT_INVALID", f"无法读取 UTF-8 JSON：{path}：{exc}") from exc


def dump_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def _sources(value: Any, path: str, errors: list[dict[str, str]]) -> list[dict[str, Any]]:
    if not isinstance(value, list) or not value:
        errors.append({"path": path, "message": "至少需要一个来源"})
        return []
    result = []
    for index, source in enumerate(value):
        source_path = f"{path}[{index}]"
        if isinstance(source, str):
            source = {"locator": source}
        if not isinstance(source, dict) or not str(source.get("locator", "")).strip():
            errors.append({"path": source_path, "message": "来源必须含非空 locator"})
            continue
        normalized = copy.deepcopy(source)
        normalized["locator"] = str(normalized["locator"]).strip()
        if "quote" in normalized:
            normalized["quote"] = str(normalized["quote"])[:500]
        result.append(normalized)
    return result


def _check_id(value: Any, path: str, errors: list[dict[str, str]]) -> bool:
    if not isinstance(value, str) or not ID_RE.fullmatch(value):
        errors.append({"path": path, "message": "ID 须匹配 [A-Za-z][A-Za-z0-9_.-]{0,63}"})
        return False
    return True


def validate_model(model: Any) -> dict[str, Any]:
    """Return a deep normalized copy; never mutate the caller's original."""
    errors: list[dict[str, str]] = []
    if not isinstance(model, dict):
        raise SkillError("MODEL_INVALID", "模型根节点必须是对象")
    result = copy.deepcopy(model)
    result["schema_version"] = SCHEMA_VERSION
    if not str(result.get("title", "")).strip():
        errors.append({"path": "title", "message": "标题不能为空"})
    canvas = result.setdefault("canvas", {})
    if not isinstance(canvas, dict):
        errors.append({"path": "canvas", "message": "canvas 必须是对象"})
        canvas = result["canvas"] = {}
    canvas.setdefault("width", 1400)
    canvas.setdefault("height", 900)
    canvas["unit"] = "px"
    for dimension in ("width", "height"):
        value = canvas[dimension]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not 640 <= value <= 4000:
            errors.append({"path": f"canvas.{dimension}", "message": "尺寸须为 640–4000 px 的数值"})

    groups = result.setdefault("groups", [])
    entities = result.setdefault("entities", [])
    relations = result.setdefault("relations", [])
    for key, value in (("groups", groups), ("entities", entities), ("relations", relations)):
        if not isinstance(value, list):
            errors.append({"path": key, "message": "必须是数组"})
            result[key] = []
    groups, entities, relations = result["groups"], result["entities"], result["relations"]
    if not entities:
        errors.append({"path": "entities", "message": "至少需要一个实体"})

    group_map: dict[str, dict[str, Any]] = {}
    entity_map: dict[str, dict[str, Any]] = {}
    relation_map: dict[str, dict[str, Any]] = {}
    all_ids: set[str] = set()

    for index, group in enumerate(groups):
        path = f"groups[{index}]"
        if not isinstance(group, dict):
            errors.append({"path": path, "message": "分组必须是对象"})
            continue
        gid = group.get("id")
        if _check_id(gid, f"{path}.id", errors):
            if gid in all_ids:
                errors.append({"path": f"{path}.id", "message": f"重复 ID：{gid}"})
            all_ids.add(gid)
            group_map[gid] = group
        if not str(group.get("label", "")).strip():
            errors.append({"path": f"{path}.label", "message": "分组标签不能为空"})
        group.setdefault("panel", "")
        if not isinstance(group["panel"], str) or len(group["panel"]) > 12:
            errors.append({"path": f"{path}.panel", "message": "子图编号须为不超过 12 字符的字符串"})
        group["sources"] = _sources(group.get("sources"), f"{path}.sources", errors)
        if "columns" in group and (isinstance(group["columns"], bool) or not isinstance(group["columns"], int) or not 1 <= group["columns"] <= 6):
            errors.append({"path": f"{path}.columns", "message": "columns 须为 1–6 的整数"})

    panel_owners: dict[str, str] = {}
    for group in groups:
        if isinstance(group, dict) and group.get("panel"):
            panel = group["panel"]
            if panel in panel_owners:
                errors.append({"path": "groups", "message": f"子图编号重复：{panel}（{panel_owners[panel]}、{group.get('id')}）"})
            else:
                panel_owners[panel] = group.get("id", "")

    for index, entity in enumerate(entities):
        path = f"entities[{index}]"
        if not isinstance(entity, dict):
            errors.append({"path": path, "message": "实体必须是对象"})
            continue
        eid = entity.get("id")
        if _check_id(eid, f"{path}.id", errors):
            if eid in all_ids:
                errors.append({"path": f"{path}.id", "message": f"重复 ID：{eid}"})
            all_ids.add(eid)
            entity_map[eid] = entity
        if not str(entity.get("label", "")).strip():
            errors.append({"path": f"{path}.label", "message": "实体标签不能为空"})
        entity.setdefault("kind", "process")
        entity.setdefault("unit", "")
        entity.setdefault("scale", 1.0)
        if isinstance(entity["scale"], bool) or not isinstance(entity["scale"], (int, float)) or not 0.6 <= entity["scale"] <= 2.5:
            errors.append({"path": f"{path}.scale", "message": "scale 须为 0.6–2.5 的数值"})
        entity["sources"] = _sources(entity.get("sources"), f"{path}.sources", errors)
        group_id = entity.get("group")
        if group_id is not None and group_id not in group_map:
            errors.append({"path": f"{path}.group", "message": f"未知分组：{group_id}"})

    for index, group in enumerate(groups):
        if not isinstance(group, dict):
            continue
        parent = group.get("parent")
        if parent is not None and parent not in group_map:
            errors.append({"path": f"groups[{index}].parent", "message": f"未知父分组：{parent}"})
        if parent == group.get("id"):
            errors.append({"path": f"groups[{index}].parent", "message": "分组不能包含自身"})

    def visit_group(gid: str, stack: set[str]) -> None:
        if gid in stack:
            errors.append({"path": "groups", "message": f"分组包含环：{gid}"})
            return
        parent = group_map[gid].get("parent")
        if parent in group_map:
            visit_group(parent, stack | {gid})

    for gid in group_map:
        visit_group(gid, set())

    for index, relation in enumerate(relations):
        path = f"relations[{index}]"
        if not isinstance(relation, dict):
            errors.append({"path": path, "message": "关系必须是对象"})
            continue
        rid = relation.get("id")
        if _check_id(rid, f"{path}.id", errors):
            if rid in all_ids:
                errors.append({"path": f"{path}.id", "message": f"重复 ID：{rid}"})
            all_ids.add(rid)
            relation_map[rid] = relation
        rtype = relation.get("type")
        if rtype not in RELATION_TYPES:
            errors.append({"path": f"{path}.type", "message": f"未知关系类型：{rtype}"})
        source, target = relation.get("source"), relation.get("target")
        if source == target:
            errors.append({"path": path, "message": "不支持自环"})
        if rtype == "contains":
            if source not in group_map:
                errors.append({"path": f"{path}.source", "message": "contains 的 source 必须是分组"})
            if target not in entity_map and target not in group_map:
                errors.append({"path": f"{path}.target", "message": "contains 的 target 必须是实体或分组"})
            if target in entity_map and entity_map[target].get("group") != source:
                errors.append({"path": path, "message": "contains 与实体 group 归属不一致"})
            if target in group_map and group_map[target].get("parent") != source:
                errors.append({"path": path, "message": "contains 与分组 parent 不一致"})
        else:
            if source not in entity_map:
                errors.append({"path": f"{path}.source", "message": f"未知实体端点：{source}"})
            if target not in entity_map:
                errors.append({"path": f"{path}.target", "message": f"未知实体端点：{target}"})
        expected_direction = "none" if rtype == "parallel" else "hierarchy" if rtype == "contains" else "source_to_target"
        if "direction" in relation and relation["direction"] != expected_direction:
            errors.append({"path": f"{path}.direction", "message": f"方向必须为 {expected_direction}"})
        relation["direction"] = expected_direction
        relation.setdefault("label", "")
        relation.setdefault("unit", "")
        relation.setdefault("weight", 1.0)
        if isinstance(relation["weight"], bool) or not isinstance(relation["weight"], (int, float)) or relation["weight"] <= 0:
            errors.append({"path": f"{path}.weight", "message": "weight 须为正数"})
        relation["sources"] = _sources(relation.get("sources"), f"{path}.sources", errors)

    if errors:
        raise SkillError("MODEL_INVALID", "模型校验失败", errors)
    return result


def apply_edit(model: dict[str, Any], edit: Any) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    if edit is None:
        return copy.deepcopy(model), []
    if not isinstance(edit, dict) or not isinstance(edit.get("operations"), list):
        raise SkillError("EDIT_INVALID", "编辑对象必须包含 operations 数组")
    revised = copy.deepcopy(model)
    records = []
    entity_map = {item["id"]: item for item in revised["entities"]}
    group_map = {item["id"]: item for item in revised["groups"]}

    for index, operation in enumerate(edit["operations"]):
        path = f"operations[{index}]"
        if not isinstance(operation, dict):
            raise SkillError("EDIT_INVALID", f"{path} 必须是对象")
        op = operation.get("op")
        oid = operation.get("id")
        if op in {"update_entity", "update_group", "update_relation", "remove_relation"} and not isinstance(oid, str):
            raise SkillError("EDIT_INVALID", f"{path}.id 必须是非空稳定 ID")
        before = None
        target = None
        if op == "update_entity":
            target = entity_map.get(oid)
            allowed = {"label", "unit"}
        elif op == "update_group":
            target = group_map.get(oid)
            allowed = {"label"}
        elif op in {"update_relation", "remove_relation"}:
            target = next((item for item in revised["relations"] if item.get("id") == oid), None)
            allowed = {"source", "target", "type", "label", "unit", "weight"}
        elif op == "add_relation":
            candidate = operation.get("relation")
            if not isinstance(candidate, dict):
                raise SkillError("EDIT_INVALID", f"{path}.relation 必须是完整关系对象")
            if any(item.get("id") == candidate.get("id") for item in revised["relations"]):
                raise SkillError("EDIT_INVALID", f"{path} 的关系 ID 已存在：{candidate.get('id')}")
            before = None
            revised["relations"].append(copy.deepcopy(candidate))
            records.append({"op": op, "id": candidate.get("id"), "before": None, "after": copy.deepcopy(candidate), "edit_locator": f"case.json#edit.operations[{index}]", "reason": operation.get("reason") or edit.get("reason", "")})
            continue
        else:
            raise SkillError("EDIT_INVALID", f"{path}.op 不支持：{op}")
        if target is None:
            raise SkillError("EDIT_INVALID", f"{path} 找不到目标 ID：{oid}")
        before = copy.deepcopy(target)
        if op == "remove_relation":
            revised["relations"] = [item for item in revised["relations"] if item.get("id") != oid]
            after = None
        else:
            changes = operation.get("set")
            if not isinstance(changes, dict) or not changes:
                raise SkillError("EDIT_INVALID", f"{path}.set 必须是非空对象")
            unknown = set(changes) - allowed
            if unknown:
                raise SkillError("EDIT_INVALID", f"{path}.set 含禁止修改字段：{sorted(unknown)}")
            target.update(copy.deepcopy(changes))
            after = copy.deepcopy(target)
        records.append({"op": op, "id": oid, "before": before, "after": after, "edit_locator": f"case.json#edit.operations[{index}]", "reason": operation.get("reason") or edit.get("reason", "")})

    return validate_model(revised), records


def relation_signature(relation: dict[str, Any]) -> dict[str, Any]:
    return {key: copy.deepcopy(relation.get(key)) for key in ("source", "target", "type", "direction", "label", "unit", "weight")}


def compare_relations(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    old = {item["id"]: item for item in before["relations"]}
    new = {item["id"]: item for item in after["relations"]}
    added = sorted(set(new) - set(old))
    removed = sorted(set(old) - set(new))
    changed = []
    reversed_ids = []
    unchanged = []
    for rid in sorted(set(old) & set(new)):
        old_signature, new_signature = relation_signature(old[rid]), relation_signature(new[rid])
        if old_signature == new_signature:
            unchanged.append(rid)
            continue
        is_reversed = (
            old[rid]["type"] in DIRECTED_TYPES
            and new[rid]["type"] in DIRECTED_TYPES
            and old[rid]["source"] == new[rid]["target"]
            and old[rid]["target"] == new[rid]["source"]
        )
        if is_reversed:
            reversed_ids.append(rid)
        fields = [key for key in old_signature if old_signature[key] != new_signature[key]]
        changed.append({"id": rid, "fields": fields, "before": old_signature, "after": new_signature, "reversed": is_reversed})
    return {
        "added": added,
        "removed": removed,
        "changed": changed,
        "reversed": reversed_ids,
        "unchanged": unchanged,
        "counts": {"before": len(old), "after": len(new), "added": len(added), "removed": len(removed), "changed": len(changed)},
        "before_edge_set": [{"id": rid, **relation_signature(old[rid])} for rid in sorted(old)],
        "after_edge_set": [{"id": rid, **relation_signature(new[rid])} for rid in sorted(new)],
    }


def provenance_text(sources: list[dict[str, Any]]) -> str:
    return " | ".join(
        f"{item['locator']}" + (f"：{item['quote']}" if item.get("quote") else "") for item in sources
    )
