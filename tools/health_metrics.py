#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ontology-lab 本体健康度指标（治理 P1 最小实现；离线 0 API）。

四维最小实现：
- **结构**：类（schema）数、类平均属性数、实例数、孤儿实例（无被引用）比例、孤儿类（无实例）比例；
- **语义**：schema 标题/描述覆盖率、实例定义覆盖率（law.formula/conditions、kp.concept_definition、report.review_queue）、
  版本引用一致性（ontology_ref 解析率）；
- **质量**：校验通过率（validate_repo 全绿=1.0，否则按实例错误折算）；
- **消费 / 生态**：可选读取本地 telemetry（`var/telemetry/consumers.json`、`ecosystem.json`，gitignored）；
  无数据时标 **N/A**（不造数），有数据时只统计仓内可计算字段并标“本地 telemetry，非生产数据”。

用法：python tools/health_metrics.py [--root PATH] [--json] [--report PATH]
阈值仅作**实验仓参考**（非企业生产经验值，不对外宣称“达标”）。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from validate_instances import (  # noqa: E402
    INSTANCE_DIR, SCHEMA_DIR, SCHEMA_FILES, REGISTRY_NAME, load_json, validate_repo,
)

SUBDIR_SCHEMA = {"laws": "domain_law", "knowledge_points": "knowledge_point",
                 "corpus": "corpus", "reports": "report"}
TELEMETRY_DIR = "var/telemetry"
CONSUMERS_FILE = "consumers.json"
ECOSYSTEM_FILE = "ecosystem.json"


def _round(value: float) -> float:
    return round(float(value), 4)




def _load_optional(path: Path):
    """读取可选 telemetry；不存在返回 None；解析失败返回 {"__load_error__": ...}。"""
    if not path.is_file():
        return None
    try:
        import json as _json
        return _json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception as exc:  # noqa: BLE001
        return {"__load_error__": str(exc)}


def _consumption_metrics(root: Path) -> dict:
    """消费方最小指标（可选本地 telemetry；无数据 → N/A，不造数）。"""
    path = root / TELEMETRY_DIR / CONSUMERS_FILE
    data = _load_optional(path)
    if data is None:
        return {"status": "N/A", "reason": "无本地消费 telemetry（var/telemetry/consumers.json 不存在）",
                "data_source": None,
                "enabled_when": "接入真实消费方并记录 consumer_id/monthly_calls/active/satisfaction 后启用"}
    if isinstance(data, dict) and "__load_error__" in data:
        return {"status": "N/A", "reason": f"telemetry 解析失败：{data['__load_error__']}",
                "data_source": str(path), "enabled_when": None}
    consumers = data.get("consumers") if isinstance(data, dict) else None
    if not isinstance(consumers, list) or not consumers:
        return {"status": "N/A", "reason": "consumers.json 无有效记录", "data_source": str(path),
                "enabled_when": None}
    valid = []
    invalid = 0
    for item in consumers:
        if not isinstance(item, dict) or not isinstance(item.get("consumer_id"), str):
            invalid += 1
            continue
        calls = item.get("monthly_calls")
        if not isinstance(calls, (int, float)) or isinstance(calls, bool) or calls < 0:
            calls = 0
        valid.append({"active": bool(item.get("active")),
                      "monthly_calls": float(calls),
                      "satisfaction": item.get("satisfaction")})
    if not valid:
        return {"status": "N/A", "reason": "consumers.json 缺少有效 consumer_id 记录",
                "data_source": str(path), "enabled_when": None}
    satisfactions = [float(x["satisfaction"]) for x in valid
                     if isinstance(x.get("satisfaction"), (int, float)) and not isinstance(x.get("satisfaction"), bool)]
    active = [x for x in valid if x["active"]]
    return {
        "status": "available（本地 telemetry，非生产数据）",
        "data_source": str(path),
        "consumer_count": len(valid),
        "monthly_calls": int(sum(x["monthly_calls"] for x in valid)),
        "active_consumer_count": len(active),
        "active_ratio": _round(len(active) / max(1, len(valid))),
        "satisfaction_avg": _round(sum(satisfactions) / len(satisfactions)) if satisfactions else None,
        "invalid_records": invalid,
        "note": "仅统计本地 telemetry；不作生产指标/对外宣称。",
    }


def _ecosystem_metrics(root: Path) -> dict:
    """生态最小指标（可选本地 telemetry；无数据 → N/A，不造数）。"""
    path = root / TELEMETRY_DIR / ECOSYSTEM_FILE
    data = _load_optional(path)
    if data is None:
        return {"status": "N/A", "reason": "无本地生态 telemetry（var/telemetry/ecosystem.json 不存在）",
                "data_source": None,
                "enabled_when": "出现第三方消费方/RFC 共建/反馈记录后启用"}
    if isinstance(data, dict) and "__load_error__" in data:
        return {"status": "N/A", "reason": f"telemetry 解析失败：{data['__load_error__']}",
                "data_source": str(path)}
    contributors = data.get("contributors") if isinstance(data, dict) else None
    feedback = data.get("external_feedback") if isinstance(data, dict) else None
    contributor_ids = [c.get("id") for c in contributors or [] if isinstance(c, dict) and c.get("id")]
    fb = feedback if isinstance(feedback, dict) else {}
    return {
        "status": "available（本地 telemetry，非生产数据）",
        "data_source": str(path),
        "contributor_count": len(contributor_ids),
        "external_feedback": {k: fb.get(k, 0) for k in ("opened", "closed", "adopted")},
        "note": "仅统计本地 telemetry；不作生态/对外宣称。",
    }


def compute(root: Path = ROOT) -> dict:
    root = Path(root)
    registry = load_json(root / SCHEMA_DIR / REGISTRY_NAME)
    current = registry.get("ontology_version") if isinstance(registry, dict) else None
    versions = (registry.get("versions") or []) if isinstance(registry, dict) else []
    # 当前版本注册的 schema 版本：必须按 registry.ontology_version 定位，
    # 不能用 versions[0]——那是历史最早的一版，registry 一旦有历史就会把
    # 全部实例误判成 stale（与 validate_instances 的结论矛盾）。
    version_map = {entry.get("ontology_version"): entry for entry in versions if isinstance(entry, dict)}
    registered = ((version_map.get(current) or {}).get("schemas") or {})
    registered_history: dict[str, set[str]] = {}
    for entry in versions:
        for schema_id, version in ((entry or {}).get("schemas") or {}).items():
            registered_history.setdefault(schema_id, set()).add(version)
    # 结构：schema 属性数
    schema_props = {}
    for filename in SCHEMA_FILES:
        name = filename.split(".")[0]
        payload = load_json(root / SCHEMA_DIR / filename)
        schema_props[name] = len((payload.get("properties") or {})) if isinstance(payload, dict) else 0
    schemas = {name for name in schema_props}
    # 实例与引用
    instances: dict[str, dict] = {}
    by_dir: dict[str, list[str]] = {}
    for directory, schema_name in SUBDIR_SCHEMA.items():
        by_dir[directory] = []
        for path in sorted((root / INSTANCE_DIR / directory).glob("*.json")):
            payload = load_json(path)
            if not isinstance(payload, dict) or "__load_error__" in payload:
                continue
            instance_id = payload.get("law_id") or payload.get("id") or payload.get("report_id") or path.stem
            instances[str(instance_id)] = {"schema": schema_name, "payload": payload, "path": str(path)}
            by_dir[directory].append(str(instance_id))
    referenced: set[str] = set()
    for record in instances.values():
        payload = record["payload"]
        refs = payload.get("references") or {}
        for key in ("laws", "knowledge_points", "corpus"):
            referenced.update(refs.get(key) or [])
        for key in ("prerequisites", "laws"):
            referenced.update(payload.get(key) or [])
    orphan_instances = [iid for iid in instances if iid not in referenced and instances[iid]["schema"] != "report"]
    instance_count = len(instances)
    orphan_schemas = [name for name in schemas
                      if not any(record["schema"] == name for record in instances.values())]

    # 语义指标
    title_ok = 0
    description_ok = 0
    for filename in SCHEMA_FILES:
        payload = load_json(root / SCHEMA_DIR / filename)
        if isinstance(payload, dict):
            title_ok += bool((payload.get("title") or "").strip())
            description_ok += bool((payload.get("description") or "").strip())
    schema_count = len(schema_props)
    definition_ok = 0
    definition_total = 0
    for record in instances.values():
        payload = record["payload"]
        if record["schema"] == "domain_law":
            definition_total += 1
            definition_ok += bool((payload.get("formula") or "").strip() and payload.get("conditions"))
        elif record["schema"] == "knowledge_point":
            definition_total += 1
            definition_ok += bool((payload.get("concept_definition") or "").strip())
        elif record["schema"] == "report":
            definition_total += 1
            definition_ok += isinstance(payload.get("review_queue"), list) and isinstance(payload.get("disclaimer"), dict)
        else:
            definition_total += 1
            definition_ok += bool(payload.get("source_status") and payload.get("license"))
    ref_ok = 0
    for record in instances.values():
        ref = record["payload"].get("ontology_ref") or {}
        if isinstance(ref, dict) and registered.get(ref.get("id")) == ref.get("version") \
                and record["payload"].get("ontology_version") == current:
            ref_ok += 1
    report = validate_repo(root)
    validation_pass_rate = 1.0 if report["ok"] else max(0.0, 1.0 - len(report["errors"]) / max(1, instance_count))

    structure = {
        "schema_count": schema_count,
        "schema_property_counts": schema_props,
        "avg_properties_per_schema": _round(sum(schema_props.values()) / max(1, schema_count)),
        "instance_count": instance_count,
        "instances_by_dir": {k: len(v) for k, v in by_dir.items()},
        "orphan_instance_count": len(orphan_instances),
        "orphan_instance_ratio": _round(len(orphan_instances) / max(1, instance_count)),
        "orphan_schema_count": len(orphan_schemas),
        "orphan_schemas": orphan_schemas,
    }
    stale_version_refs = sum(
        1 for record in instances.values()
        if isinstance(record["payload"].get("ontology_ref"), dict)
        and registered.get(record["payload"]["ontology_ref"].get("id"))
        != record["payload"]["ontology_ref"].get("version"))
    semantic = {
        "schema_title_coverage": _round(title_ok / max(1, schema_count)),
        "schema_description_coverage": _round(description_ok / max(1, schema_count)),
        "instance_definition_coverage": _round(definition_ok / max(1, definition_total)),
        "version_ref_consistency": _round(ref_ok / max(1, instance_count)),
        "stale_version_ref_count": stale_version_refs,
        "stale_version_ref_ratio": _round(stale_version_refs / max(1, instance_count)),
        "version_history_entries": {sid: sorted(vers) for sid, vers in registered_history.items()},
    }
    quality = {"validation_pass": report["ok"], "validation_pass_rate": _round(validation_pass_rate),
               "validator_errors": len(report["errors"])}
    consumption = _consumption_metrics(root)
    ecosystem = _ecosystem_metrics(root)
    # 简易状态（参考阈值，仅内部）
    warn = []
    if structure["orphan_instance_ratio"] > 0.2:
        warn.append("orphan_instance_ratio > 0.2（参考阈值）")
    if semantic["schema_description_coverage"] < 1.0:
        warn.append("schema description 覆盖不足 100%")
    if semantic["version_ref_consistency"] < 1.0:
        warn.append("version_ref_consistency < 1.0")
    if not quality["validation_pass"]:
        warn.append("validator 未全绿")
    if consumption.get("status", "").startswith("available") and consumption.get("active_ratio", 1.0) < 0.4:
        warn.append("consumption.active_ratio < 0.4（参考阈值）")
    if semantic["stale_version_ref_ratio"] > 0:
        warn.append("存在引用非当前版本 ontology_ref 的实例（stale_version_ref_ratio>0）")
    status = "FAIL" if not quality["validation_pass"] else ("WARN" if warn else "OK")
    return {
        "root": str(root),
        "ontology_version": current,
        "status": status,
        "dimensions": {
            "structure": structure,
            "semantic": semantic,
            "quality": quality,
            "consumption": consumption,
            "ecosystem": ecosystem,
        },
        "warnings": warn,
        "note": "经验参考值仅用于实验仓自查；不对外宣称健康度达标；消费/生态仅有本地 telemetry 时才统计，否则 N/A、不造数。",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ontology-lab 健康度最小指标（结构/语义/质量；消费生态 N/A）")
    parser.add_argument("--root", default=str(ROOT))
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--report", default=None)
    args = parser.parse_args(argv)
    result = compute(Path(args.root))
    if args.report:
        Path(args.report).write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"健康度：{result['status']}（ontology {result['ontology_version']}）")
        for name in ("structure", "semantic", "quality"):
            print(f"  [{name}] {json.dumps(result['dimensions'][name], ensure_ascii=False)}")
        for name in ("consumption", "ecosystem"):
            dim = result["dimensions"][name]
            print(f"  [{name}] {dim['status']}")
            if dim.get("status", "").startswith("available"):
                print(f"       {json.dumps({k: v for k, v in dim.items() if k not in ('reason', 'note', 'data_source')}, ensure_ascii=False)}")
            else:
                print(f"       原因：{dim.get('reason')}")
        for warning in result["warnings"]:
            print(f"  - 警告：{warning}")
    return 0 if result["status"] != "FAIL" else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
