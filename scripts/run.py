"""Runtime entry point for the installed editable relationship schematic skill."""
from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from layout import build_layout, reuse_layout
from model import SkillError, apply_edit, compare_relations, dump_json, load_json, provenance_text, validate_model
from render import export_all, render_svg
from verify import file_record, sha256, verify_pdf, verify_png, verify_preservation, verify_svg_and_geometry

SKILL_VERSION = "1.0.0"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="生成带出处的分层可编辑科研关系示意图，并执行局部编辑与导出检查。")
    parser.add_argument("--input-dir", type=Path, default=Path("/input"))
    parser.add_argument("--work-dir", type=Path, default=Path("/app/work"))
    parser.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    parser.add_argument("--model", type=Path, help="由实际材料整理得到的规范化模型 JSON")
    parser.add_argument("--edit", type=Path, help="局部编辑 operations JSON")
    return parser.parse_args(argv)


def _resolve(base: Path, value: str | Path) -> Path:
    path = Path(value)
    return path if path.is_absolute() else (base / path).resolve()


def _read_task(input_dir: Path) -> str:
    path = input_dir / "task.md"
    try:
        return path.read_text(encoding="utf-8-sig")
    except FileNotFoundError as exc:
        raise SkillError("INPUT_NOT_FOUND", f"缺少 task.md：{path}") from exc
    except UnicodeError as exc:
        raise SkillError("INPUT_INVALID", f"task.md 必须为 UTF-8：{path}") from exc


def _material_paths(case: dict[str, Any], input_dir: Path) -> list[dict[str, Any]]:
    records = []
    materials = case.get("materials", [])
    if isinstance(materials, list):
        for index, item in enumerate(materials):
            if isinstance(item, str):
                records.append({"path": _resolve(input_dir, item), "role": "material"})
            elif isinstance(item, dict) and item.get("path"):
                records.append({"path": _resolve(input_dir, item["path"]), "role": item.get("role", "material"), "declared_type": item.get("type")})
            elif isinstance(item, dict) and item.get("content") is not None:
                content = str(item["content"]).encode("utf-8")
                records.append({"inline_index": index, "role": item.get("role", "material"), "bytes": len(content), "sha256": hashlib.sha256(content).hexdigest(), "status": "inline_text_recorded"})
    return records


def inventory_sources(case: dict[str, Any], input_dir: Path, task_text: str) -> list[dict[str, Any]]:
    records = _material_paths(case, input_dir)
    known = {record["path"] for record in records if "path" in record}
    supported = {".json", ".jsonl", ".md", ".txt", ".csv", ".tsv", ".png", ".jpg", ".jpeg", ".webp", ".svg", ".pdf"}
    for path in sorted(input_dir.rglob("*")):
        if path.is_file() and path.suffix.lower() in supported and path not in known and path.name not in {"case.json", "task.md"}:
            records.append({"path": path, "role": "discovered_material"})
    inventory = []
    for record in records:
        if "path" not in record:
            inventory.append(record)
            continue
        path = record["path"]
        item = {"role": record["role"], "path": str(path), "name": path.name}
        if not path.is_file():
            item.update({"status": "missing", "error": "MATERIAL_NOT_FOUND"})
        else:
            item.update({"bytes": path.stat().st_size, "sha256": sha256(path), "status": "available"})
            if path.suffix.lower() in {".json", ".jsonl", ".md", ".txt", ".csv", ".tsv", ".svg"}:
                try:
                    path.read_text(encoding="utf-8-sig")
                    item["text_encoding"] = "UTF-8"
                except UnicodeError:
                    item.update({"status": "invalid_text", "error": "MATERIAL_NOT_UTF8"})
            else:
                item["interpretation"] = "由执行 agent 读取实际图像或 PDF；脚本不伪造语义抽取"
        inventory.append(item)
    inventory.append({"role": "task", "path": str(input_dir / "task.md"), "bytes": len(task_text.encode("utf-8")), "sha256": hashlib.sha256(task_text.encode("utf-8")).hexdigest(), "status": "read"})
    return inventory


def select_model(args: argparse.Namespace, case: dict[str, Any], input_dir: Path) -> dict[str, Any]:
    if args.model:
        return load_json(args.model)
    for key in ("schematic", "model"):
        if isinstance(case.get(key), dict):
            return case[key]
    if case.get("model_path"):
        return load_json(_resolve(input_dir, case["model_path"]))
    raise SkillError("MODEL_REQUIRED", "未找到规范化模型；请先依据实际文字、草图和表格建立 /app/work/model.json，再用 --model 传入")


def select_edit(args: argparse.Namespace, case: dict[str, Any], input_dir: Path) -> Any:
    if args.edit:
        return load_json(args.edit)
    if case.get("edit") is not None:
        return case["edit"]
    if case.get("edit_path"):
        return load_json(_resolve(input_dir, case["edit_path"]))
    return None


def model_source_references(model: dict[str, Any]) -> list[dict[str, Any]]:
    references = []
    for collection in ("groups", "entities", "relations"):
        for item in model[collection]:
            for source in item["sources"]:
                references.append({"object_type": collection[:-1], "object_id": item["id"], **copy.deepcopy(source)})
    return references


def write_csv_tables(model: dict[str, Any], final_dir: Path) -> None:
    group_panels = {group["id"]: group.get("panel", "") for group in model["groups"]}
    with (final_dir / "entities.csv").open("w", encoding="utf-8", newline="") as handle:
        fields = ["entity_id", "label", "kind", "group_id", "panel", "scale", "unit", "source_locators", "source_quotes"]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for item in model["entities"]:
            writer.writerow({
                "entity_id": item["id"], "label": item["label"], "kind": item["kind"], "group_id": item.get("group", ""),
                "panel": group_panels.get(item.get("group"), ""), "scale": item["scale"], "unit": item.get("unit", ""),
                "source_locators": provenance_text(item["sources"]),
                "source_quotes": json.dumps([source.get("quote", "") for source in item["sources"]], ensure_ascii=False),
            })
    with (final_dir / "relations.csv").open("w", encoding="utf-8", newline="") as handle:
        fields = ["relation_id", "source_id", "target_id", "type", "direction", "label", "weight", "unit", "rendered_as", "source_locators", "source_quotes"]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for item in model["relations"]:
            writer.writerow({
                "relation_id": item["id"], "source_id": item["source"], "target_id": item["target"], "type": item["type"],
                "direction": item["direction"], "label": item.get("label", ""), "weight": item["weight"], "unit": item.get("unit", ""),
                "rendered_as": "group_boundary" if item["type"] == "contains" else "tee" if item["type"] == "inhibition" else "arrow" if item["direction"] == "source_to_target" else "parallel_line",
                "source_locators": provenance_text(item["sources"]),
                "source_quotes": json.dumps([source.get("quote", "") for source in item["sources"]], ensure_ascii=False),
            })


def base_result(case_id: Any, output_contract: Any) -> dict[str, Any]:
    return {
        "case_id": case_id,
        "output_contract": copy.deepcopy(output_contract),
        "skill_version": SKILL_VERSION,
        "schema_version": "1.0",
        "status": "running",
        "primary_outputs": {},
        "files": [],
        "sources": {"inventory": None, "model_reference_count": 0},
        "changes": {"edit_applied": False, "operations": [], "rollback": "使用 original/model.json 且不应用编辑即可回退"},
        "uncertainties": [],
        "limitations": [],
        "human_confirmation": [],
        "validation": {"passed": False, "report": "validation.json"},
    }


def write_result(output_dir: Path, result: dict[str, Any]) -> None:
    result["files"] = [file_record(path, output_dir) for path in sorted(output_dir.rglob("*")) if path.is_file() and path.name != "result.json"]
    dump_json(output_dir / "result.json", result)


def render_scene(model: dict[str, Any], layout: dict[str, Any], destination: Path) -> dict[str, Any]:
    destination.mkdir(parents=True, exist_ok=True)
    dump_json(destination / "model.json", model)
    dump_json(destination / "layout.json", layout)
    svg_path = destination / "schematic.svg"
    render_svg(model, layout, svg_path)
    try:
        export = export_all(svg_path, destination / "schematic.png", destination / "schematic.pdf", int(layout["canvas"]["width"]), int(layout["canvas"]["height"]))
    except RuntimeError as exc:
        raise SkillError("EXPORT_FAILED", str(exc), {"svg": str(svg_path)}) from exc
    scene = verify_svg_and_geometry(model, layout, svg_path)
    scene["png"] = verify_png(destination / "schematic.png", export["png_expected_size"])
    scene["pdf"] = verify_pdf(destination / "schematic.pdf")
    scene["export"] = export
    scene["passed"] = bool(scene["passed"] and scene["png"]["passed"] and scene["pdf"]["passed"])
    return scene


def execute(args: argparse.Namespace) -> dict[str, Any]:
    args.work_dir.mkdir(parents=True, exist_ok=True)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    case_path = args.input_dir / "case.json"
    case = load_json(case_path)
    if not isinstance(case, dict):
        raise SkillError("INPUT_INVALID", "case.json 根节点必须是对象")
    if "case_id" not in case or "output_contract" not in case:
        raise SkillError("INPUT_INVALID", "case.json 必须包含 case_id 和 output_contract")
    result = base_result(case["case_id"], case["output_contract"])
    write_result(args.output_dir, result)
    task_text = _read_task(args.input_dir)
    inventory = inventory_sources(case, args.input_dir, task_text)
    checklist = {
        "case_id": case["case_id"],
        "output_contract": copy.deepcopy(case["output_contract"]),
        "task": task_text,
        "materials": inventory,
        "edit_scope": "仅 edit.operations 白名单字段；未列出对象保持不变",
        "forbidden": "不得按题名或示例补造内容，不得重编号未修改对象，不得伪造导出",
    }
    dump_json(args.work_dir / "input_checklist.json", checklist)
    dump_json(args.output_dir / "sources.json", {"materials": inventory, "model_references": []})
    result["sources"] = {"inventory": "sources.json", "model_reference_count": 0}
    material_issues = [item for item in inventory if item.get("status") in {"missing", "invalid_text"}]
    if material_issues:
        raise SkillError("MATERIAL_NOT_FOUND", "声明材料缺失或不是有效 UTF-8 文本", material_issues)
    raw_model = select_model(args, case, args.input_dir)
    dump_json(args.work_dir / "model.input.json", raw_model)
    dump_json(args.output_dir / "original" / "model.input.json", raw_model)
    original = validate_model(raw_model)
    dump_json(args.work_dir / "model.validated.json", original)
    edit = select_edit(args, case, args.input_dir)
    final, operations = apply_edit(original, edit)
    edge_diff = compare_relations(original, final)
    dump_json(args.work_dir / "model.final.json", final)

    original_layout = build_layout(original)
    original_check = render_scene(original, original_layout, args.output_dir / "original")
    write_csv_tables(original, args.output_dir / "original")
    write_result(args.output_dir, result)
    if edit is None:
        final_layout = copy.deepcopy(original_layout)
    else:
        changed_relations = set(edge_diff["added"] + edge_diff["removed"] + [item["id"] for item in edge_diff["changed"]])
        final_layout = reuse_layout(original_layout, final, changed_relations)
    final_check = render_scene(final, final_layout, args.output_dir / "final")
    write_csv_tables(final, args.output_dir / "final")
    preservation = verify_preservation(original, final, original_layout, final_layout, args.output_dir / "original/schematic.svg", args.output_dir / "final/schematic.svg")
    changes = {
        "edit_applied": edit is not None,
        "operations": operations,
        "edge_diff": edge_diff,
        "unchanged_entities": [item["id"] for item in original["entities"] if item == next((other for other in final["entities"] if other["id"] == item["id"]), None)],
        "unchanged_groups": [item["id"] for item in original["groups"] if item == next((other for other in final["groups"] if other["id"] == item["id"]), None)],
        "preservation": preservation,
        "rollback": "以 original/model.json 为输入并省略 --edit，可重建原始图层与导出文件",
    }
    dump_json(args.output_dir / "changes.json", changes)
    references = model_source_references(final)
    dump_json(args.output_dir / "sources.json", {"materials": inventory, "model_references": references})
    validation = {
        "passed": bool(original_check["passed"] and final_check["passed"] and preservation["passed"]),
        "original": original_check,
        "final": final_check,
        "preservation": preservation,
        "edge_diff_summary": edge_diff["counts"] | {"reversed": edge_diff["reversed"]},
    }
    dump_json(args.output_dir / "validation.json", validation)
    result.update({
        "status": "success" if validation["passed"] else "partial",
        "primary_outputs": {
            "svg": "final/schematic.svg", "png": "final/schematic.png", "pdf": "final/schematic.pdf",
            "entities": "final/entities.csv", "relations": "final/relations.csv", "model": "final/model.json",
        },
        "sources": {"inventory": "sources.json", "model_reference_count": len(references)},
        "changes": {"edit_applied": edit is not None, "operation_count": len(operations), "edge_diff": edge_diff["counts"], "reversed": edge_diff["reversed"], "report": "changes.json", "rollback": changes["rollback"]},
        "uncertainties": copy.deepcopy(final.get("uncertainties", [])),
        "limitations": ["交叉、碰撞和小尺寸检查采用确定性几何与字号阈值，不能替代对材料语义和因果主张的人工审校。"],
        "human_confirmation": [] if validation["passed"] else ["validation.json 中存在未通过项，需按对象 ID 复核或修订。"],
        "validation": {"passed": validation["passed"], "report": "validation.json"},
    })
    if not validation["passed"]:
        result["limitations"].append("本次存在未通过的结构、几何或导出检查；成品保留供定位，不标记为完全通过。")
    write_result(args.output_dir, result)
    return result


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    result = base_result("unknown", {})
    try:
        result = execute(args)
        print(json.dumps({"case_id": result["case_id"], "status": result["status"], "output": str(args.output_dir)}, ensure_ascii=False))
        return 0
    except SkillError as exc:
        try:
            case = load_json(args.input_dir / "case.json")
            if isinstance(case, dict):
                result = base_result(case.get("case_id", "unknown"), case.get("output_contract", {}))
        except Exception:
            pass
        result.update({"status": "failed", "error": {"code": exc.code, "message": exc.message, "details": exc.details}, "limitations": ["执行未完成；不得将已生成文件视为通过科学审校。"]})
        if (args.output_dir / "sources.json").is_file():
            result["sources"] = {"inventory": "sources.json", "model_reference_count": 0}
        args.output_dir.mkdir(parents=True, exist_ok=True)
        write_result(args.output_dir, result)
        print(json.dumps({"status": "failed", "code": exc.code, "message": exc.message}, ensure_ascii=False), file=sys.stderr)
        return 2
    except Exception as exc:
        result.update({"status": "failed", "error": {"code": "EXECUTION_FAILED", "message": str(exc), "details": []}, "limitations": ["发生未预期执行错误，详见错误信息。"]})
        args.output_dir.mkdir(parents=True, exist_ok=True)
        write_result(args.output_dir, result)
        print(json.dumps({"status": "failed", "code": "EXECUTION_FAILED", "message": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

