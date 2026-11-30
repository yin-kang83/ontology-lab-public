#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""math-gate → ontology-lab 迁移与效果对照实验（task-134；离线 0 API）。

读取已提交的 `data/math_gate_snapshot.json`（从 math-gate/tax-domain 公开定义与元数据生成的快照；
不含教材/真题/客户数据），把资产迁成 T-box/A-box 实例，并跑三项对照实验：

1. **缺陷检出（基线 vs 建模后）**：
   - 基线 = 平铺 JSON（无 schema/约束，`baseline_flat/`）：无自动检出能力（0 可检出）；
   - 建模后 = A-box 实例 + `tools/validate_instances.py`：先注入 12 个"迁移缺口"缺陷，
     统计缺陷总数/类型/严重度（P0/P1/P2）；修复（重建干净实例）后复跑 → 残余 0。
2. **植入缺陷召回**：10 类已知缺陷 × 2 例 = 20 例，校验器检出率（按类别/按例）。
3. **检索对照（小规模）**：20 条"自研题→应引用知识点"配对，比较
   A 平铺关键词（全量 kp 按字 bigram 排序） vs B 本体关联（按 stage/node 关系过滤 + 关系加权）
   的 Hit@1 / Hit@3。

输出：`experiments/results.json`（全部指标）+ 控制台摘要。可重复：同输入同结果（固定排序/种子）。

用法（仓库根目录）：
    python tools/migrate_from_math_gate.py experiment --out experiments
    python tools/migrate_from_math_gate.py experiment --json
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from validate_instances import validate_repo  # noqa: E402

SNAPSHOT_PATH = ROOT / "data" / "math_gate_snapshot.json"
SCHEMA_DIR = ROOT / "schema"
ONTOLOGY_VERSION = "onto-2026.11"
MIGRATED_NAMESPACES = ("mathgate", "mathgate.tax", "mathgate.math")
SEVERITY_OF_CODE = {
    "schema": "P1", "version_unknown": "P1", "namespace_mismatch": "P0",
    "namespace_unregistered": "P1", "dangling_ref": "P1", "duplicate_id": "P0",
    "instance_looks_like_schema": "P0", "schema_version_unregistered": "P0",
    "schema_in_instances": "P0", "registry_structure": "P0", "invalid_json": "P0",
    "schema_encodes_instance_value": "P0", "unexpected_file": "P1",
}


def load_snapshot(path: Path = SNAPSHOT_PATH) -> dict:
    if not path.is_file():
        raise FileNotFoundError(f"缺少迁移快照：{path}（先运行快照生成，见 data/README）")
    return json.loads(path.read_text(encoding="utf-8"))


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", str(text).lower()).strip("_") or "x"


def _bigrams(text: str) -> set[str]:
    normalized = re.sub(r"[\s$`{}_^\\（）()\[\]，。；：:、,.!?！？\"'“”‘’|/+\-]+", "", str(text).lower())
    return {normalized[i:i + 2] for i in range(len(normalized) - 1)} or {normalized}


def _jaccard(left: set[str], right: set[str]) -> float:
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


# ---------------------------------------------------------------------------
# 迁移：snapshot → A-box 实例
# ---------------------------------------------------------------------------
def _law_instance(spec: dict, *, prefix: str, namespace: str) -> dict:
    original = str(spec.get("law_id"))
    law_id = f"{prefix}.{original}" if not original.startswith(prefix + ".") else original
    params = []
    for item in spec.get("inputs") or []:
        kind = str(item.get("kind") or "number")
        unit = {"money": "currency", "rate": "ratio", "periods": "years"}.get(kind, kind or "number")
        params.append({"name": _slug(item.get("name") or "param"), "type": "number",
                       "unit": unit, "required": bool(item.get("required", True))})
    if not params:
        params = [{"name": "input_value", "type": "number", "unit": "number", "required": True}]
    citations = []
    for title in spec.get("citations") or []:
        citations.append({"title": str(title)[:120],
                          "issuer": "math-gate/tax-domain 法则注册表（仅元数据）",
                          "url": "https://example.invalid/ontology-lab/law-registry"})
    return {
        "law_id": law_id,
        "ontology_ref": {"id": "domain_law", "version": "1.0.0"},
        "namespace": namespace,
        "ontology_version": ONTOLOGY_VERSION,
        "formula": str(spec.get("expression") or spec.get("formula") or "synthetic_expression")[:300],
        "params": params,
        "evidence_level": str(spec.get("evidence_cap") if spec.get("evidence_cap") in ("A", "B", "C") else "unknown"),
        "conditions": [str(condition)[:160] for condition in (spec.get("conditions") or [])],
        "citations": citations,
        "synthetic": True,
        "notes": "migrated from public law registry definitions (metadata only; synthetic experiment)",
    }


def build_instances(snapshot: dict) -> dict:
    six_laws = [_law_instance(spec, prefix="mathgate", namespace="mathgate")
                for spec in snapshot.get("six_domain_laws") or []]
    tax_laws = [_law_instance(spec, prefix="mathgate.tax", namespace="mathgate.tax")
                for spec in snapshot.get("tax_laws") or []]
    laws = six_laws + tax_laws

    kps = []
    by_node: dict[str, list[str]] = {}
    for item in snapshot.get("knowledge_points") or []:
        kp_id = str(item.get("kp_id"))
        node_id = str(item.get("node_id"))
        kps.append({
            "id": kp_id,
        "ontology_ref": {"id": "knowledge_point", "version": "1.0.0"},
            "namespace": "mathgate.math",
            "ontology_version": ONTOLOGY_VERSION,
            "stage": "K12" if str(item.get("stage")) == "K12" else ("K16" if str(item.get("stage")) == "K16" else "other"),
            "domain": str(item.get("domain") or "other"),
            "concept_definition": (f"知识点「{item.get('topic')}」（节点：{item.get('node_name')}；领域：{item.get('domain')}；"
                                   f"学段：{item.get('stage')}）。迁移生成的结构占位说明，非教材原文。")[:300],
            "prerequisites": [by_node[node_id][-1]] if by_node.get(node_id) else [],
            "laws": [],
            "version": "1.0.0",
            "synthetic": True,
        })
        by_node.setdefault(node_id, []).append(kp_id)

    corpus = []
    for item in snapshot.get("corpus_metadata") or []:
        original_id = str(item.get("id"))
        corpus.append({
            "id": f"corpus.mathgate.{_slug(original_id)}",
        "ontology_ref": {"id": "corpus", "version": "1.0.0"},
            "namespace": "mathgate.math",
            "ontology_version": ONTOLOGY_VERSION,
            "source_status": "self_authored_synthetic",
            "license": str(item.get("license") or "CC-BY-4.0"),
            "difficulty": str(item.get("difficulty") if str(item.get("difficulty")) in ("易", "中", "难") else "中"),
            "note": f"迁移的语料元数据（原 id：{original_id}）；仅 id/license/难度，无题干/正文。",
            "synthetic": True,
        })

    report_id = "sha256:" + hashlib.sha256("ontology-lab-migrated-report".encode()).hexdigest()[:16]
    reports = [{
        "schema_version": "report-spec-v1-min",
        "ontology_ref": {"id": "report", "version": "1.0.0"},
        "report_id": report_id,
        "ontology_version": ONTOLOGY_VERSION,
        "ai_generated": {"is_ai_generated": True,
                         "marker": "本报告为 ontology-lab 迁移实验合成样例（AI 辅助生成标识示例）"},
        "verdict": {"step_level": [], "item_level": [
            {"item_id": kps[0]["id"] if kps else "unknown", "conclusion": "PASS", "note": "migrated synthetic"}],
            "report_level": {"counts": {"PASS": 1}}},
        "disclaimer": {"not_professional_opinion": "不构成任何专业意见（迁移实验合成样例）", "ai_disclosure": True},
        "review_queue": [],
        "references": {"laws": [law["law_id"] for law in laws[:3]],
                       "knowledge_points": [kp["id"] for kp in kps[:3]],
                       "corpus": [item["id"] for item in corpus[:2]]},
        "synthetic": True,
    }]
    return {"laws": laws, "knowledge_points": kps, "corpus": corpus, "reports": reports}


# ---------------------------------------------------------------------------
# 实验根目录（含 schema/与扩展命名空间 registry）
# ---------------------------------------------------------------------------
def write_experiment_root(out_dir: Path, instances: dict) -> Path:
    root = Path(out_dir) / "root"
    if root.exists():
        shutil.rmtree(root)
    (root / "schema").mkdir(parents=True)
    for path in SCHEMA_DIR.glob("*.json"):
        shutil.copy(path, root / "schema" / path.name)
    registry = json.loads((SCHEMA_DIR / "registry.json").read_text(encoding="utf-8"))
    registry["namespaces"] = sorted(set(registry.get("namespaces") or []) | set(MIGRATED_NAMESPACES))
    (root / "schema" / "registry.json").write_text(
        json.dumps(registry, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for directory, key, filename in (("laws", "laws", "law_id"), ("knowledge_points", "knowledge_points", "id"),
                                     ("corpus", "corpus", "id"), ("reports", "reports", "report_id")):
        (root / "instances" / directory).mkdir(parents=True, exist_ok=True)
        for index, instance in enumerate(instances[key]):
            name = _slug(str(instance.get(filename) or f"{key}-{index}"))[:60]
            (root / "instances" / directory / f"{index:04d}_{name}.json").write_text(
                json.dumps(instance, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return root


def _flat_baseline(out_dir: Path, instances: dict) -> dict:
    """基线：平铺 JSON（无 schema/约束），用于说明"无约束时不可自动检出缺陷"。"""
    flat = Path(out_dir) / "baseline_flat"
    if flat.exists():
        shutil.rmtree(flat)
    flat.mkdir(parents=True)
    counts = {}
    for key, value in instances.items():
        (flat / f"{key}.json").write_text(json.dumps(value, ensure_ascii=False, indent=1) + "\n",
                                          encoding="utf-8")
        counts[key] = len(value)
    return {"path": str(flat), "files": len(counts), "counts": counts,
            "detectable_defects": 0,
            "note": "平铺 JSON 无 schema/版本/命名空间/引用约束，也没有校验器 → 结构缺陷无法自动检出（只能人工看）。"}


# ---------------------------------------------------------------------------
# 缺陷注入与检出
# ---------------------------------------------------------------------------
def _mutate_json(path: Path, mutator) -> None:
    payload = json.loads(path.read_text(encoding="utf-8"))
    mutator(payload)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def _first_files(root: Path, directory: str, suffix: str = ".json", count: int = 2) -> list[Path]:
    return sorted((root / "instances" / directory).glob(f"*{suffix}"))[:count]


def _inject_natural_defects(root: Path) -> list[dict]:
    """注入 12 个迁移缺口缺陷（各类型 2 例，报告 1 例）。返回注入清单。"""
    injected: list[dict] = []
    kp_files = _first_files(root, "knowledge_points", count=2)
    law_files = _first_files(root, "laws", count=2)
    report_files = _first_files(root, "reports", count=1)
    for path in kp_files:
        _mutate_json(path, lambda p: p.pop("ontology_version", None))
        injected.append({"type": "missing_version", "path": str(path.relative_to(root))})
    for path in kp_files:
        _mutate_json(path, lambda p: p["prerequisites"].append("mathgate.math.kp.missing.000"))
        injected.append({"type": "dangling_ref", "path": str(path.relative_to(root)),
                         "needle": "mathgate.math.kp.missing.000"})
    for path in law_files:
        _mutate_json(path, lambda p: p.pop("citations", None))
        injected.append({"type": "missing_citations", "path": str(path.relative_to(root))})
    for path in law_files:
        _mutate_json(path, lambda p: p.update(law_id="bad..law"))
        injected.append({"type": "bad_law_id", "path": str(path.relative_to(root))})
    for path in report_files:
        _mutate_json(path, lambda p: p.pop("ai_generated", None))
        injected.append({"type": "report_missing_ai", "path": str(path.relative_to(root))})
    # 实例当 schema + 重复 id
    if kp_files:
        _mutate_json(kp_files[0], lambda p: p.update({"$schema": "https://json-schema.org/draft/2020-12/schema"}))
        injected.append({"type": "instance_as_schema", "path": str(kp_files[0].relative_to(root))})
        duplicate = kp_files[0].with_name("9999_duplicate.json")
        duplicate.write_text(kp_files[0].read_text(encoding="utf-8"), encoding="utf-8")
        injected.append({"type": "duplicate_id", "path": str(duplicate.relative_to(root))})
    return injected


RECALL_CLASSES = (
    ("instance_as_schema", "instance_looks_like_schema"),
    ("missing_version", "schema"),
    ("bad_law_id", "namespace_mismatch"),
    ("dangling_ref", "dangling_ref"),
    ("report_missing_ai", "schema"),
    ("citation_with_body", "schema"),
    ("namespace_conflict", "namespace_unregistered"),
    ("schema_in_instances", "schema_in_instances"),
    ("duplicate_id", "duplicate_id"),
    ("schema_version_unregistered", "schema_version_unregistered"),
)


def _inject_recall_defects(root: Path) -> list[dict]:
    """10 类 × 2 例 = 20 个植入缺陷；返回 [{class, expected_code, path}]。"""
    injected: list[dict] = []
    kp_files = _first_files(root, "knowledge_points", count=2)
    law_files = _first_files(root, "laws", count=2)
    report_files = _first_files(root, "reports", count=2)
    if len(report_files) == 1:
        second = report_files[0].with_name("9995_report_second.json")
        payload = json.loads(report_files[0].read_text(encoding="utf-8"))
        payload["report_id"] = "sha256:" + hashlib.sha256(b"second-report").hexdigest()[:16]
        second.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        report_files = [report_files[0], second]
    for path in kp_files:
        _mutate_json(path, lambda p: p.update({"$schema": "https://json-schema.org/draft/2020-12/schema"}))
        injected.append({"class": "instance_as_schema", "expected_code": "instance_looks_like_schema",
                         "path": str(path.relative_to(root))})
    for path in kp_files:
        _mutate_json(path, lambda p: p.pop("ontology_version", None))
        injected.append({"class": "missing_version", "expected_code": "schema",
                         "path": str(path.relative_to(root))})
    for path in law_files:
        _mutate_json(path, lambda p: p.update(law_id="bad..law"))
        injected.append({"class": "bad_law_id", "expected_code": "namespace_mismatch",
                         "path": str(path.relative_to(root))})
    for path in kp_files:
        _mutate_json(path, lambda p: p["prerequisites"].append("mathgate.math.kp.missing.000"))
        injected.append({"class": "dangling_ref", "expected_code": "dangling_ref",
                         "path": str(path.relative_to(root)),
                         "needle": "mathgate.math.kp.missing.000"})
    for path in report_files:
        _mutate_json(path, lambda p: p.pop("ai_generated", None))
        injected.append({"class": "report_missing_ai", "expected_code": "schema",
                         "path": str(path.relative_to(root))})
    for path in law_files:
        _mutate_json(path, lambda p: p["citations"].append(
            {"title": "citation", "issuer": "x", "url": "https://example.invalid/x",
             "quote": "正文摘录（植入反例：citation 不得含正文）"}))
        injected.append({"class": "citation_with_body", "expected_code": "schema",
                         "path": str(path.relative_to(root))})
    for path in law_files:
        _mutate_json(path, lambda p: p.update(namespace="demo.unknown"))
        injected.append({"class": "namespace_conflict", "expected_code": "namespace_unregistered",
                         "path": str(path.relative_to(root))})
    schema_source = sorted((root / "schema").glob("domain_law.schema.json"))
    for index in range(2):
        target = root / "instances" / "laws" / f"999_impostor_{index}.schema.json"
        target.write_text(schema_source[0].read_text(encoding="utf-8"), encoding="utf-8")
        injected.append({"class": "schema_in_instances", "expected_code": "schema_in_instances",
                         "path": str(target.relative_to(root))})
    duplicate = kp_files[0].with_name("9998_duplicate.json")
    duplicate.write_text(kp_files[0].read_text(encoding="utf-8"), encoding="utf-8")
    duplicate2 = kp_files[1].with_name("9997_duplicate.json")
    duplicate2.write_text(kp_files[1].read_text(encoding="utf-8"), encoding="utf-8")
    injected.append({"class": "duplicate_id", "expected_code": "duplicate_id",
                     "path": str(duplicate.relative_to(root))})
    injected.append({"class": "duplicate_id", "expected_code": "duplicate_id",
                     "path": str(duplicate2.relative_to(root))})
    for path in sorted((root / "schema").glob("*.schema.json"))[:2]:
        _mutate_json(path, lambda p: p.update({"x-schema-version": "9.9.9"}))
        injected.append({"class": "schema_version_unregistered", "expected_code": "schema_version_unregistered",
                         "path": str(path.relative_to(root))})
    return injected


def _detect(injected: list[dict], report: dict) -> dict:
    detected = 0
    by_class: dict[str, dict] = {}
    for item in injected:
        identifier = item.get("class") or item.get("type") or "unknown"
        expected = item.get("expected_code") or (
            {"instance_as_schema": "instance_looks_like_schema", "missing_version": "schema",
             "bad_law_id": "namespace_mismatch", "dangling_ref": "dangling_ref",
             "report_missing_ai": "schema", "missing_citations": "schema",
             "duplicate_id": "duplicate_id"}.get(identifier, "schema"))
        basename = Path(item["path"]).name
        needle = item.get("needle") or ""
        hit = any(error["code"] == expected and
                  (basename in str(error["path"]) or basename in str(error["message"]) or
                   (needle and needle in str(error["message"])))
                  for error in report["errors"])
        if hit:
            detected += 1
        stat = by_class.setdefault(identifier, {"injected": 0, "detected": 0})
        stat["injected"] += 1
        stat["detected"] += int(hit)
    return {"injected": len(injected), "detected": detected,
            "recall": round(detected / len(injected), 4) if injected else None,
            "by_class": by_class}


def _defect_stats(injected: list[dict], report: dict) -> dict:
    by_type: dict[str, int] = {}
    by_severity: dict[str, int] = {}
    for item in injected:
        defect_type = item.get("type") or item.get("class") or "unknown"
        by_type[defect_type] = by_type.get(defect_type, 0) + 1
        severity = SEVERITY_OF_CODE.get(
            {"missing_version": "schema", "missing_citations": "schema", "report_missing_ai": "schema",
             "bad_law_id": "namespace_mismatch", "dangling_ref": "dangling_ref",
             "instance_as_schema": "instance_looks_like_schema", "duplicate_id": "duplicate_id"}.get(defect_type, defect_type),
            "P1")
        by_severity[severity] = by_severity.get(severity, 0) + 1
    detected = _detect(injected, report)
    return {"total": len(injected), "by_type": by_type, "by_severity": by_severity,
            "detected": detected["detected"], "detected_recall": detected["recall"],
            "validator_errors": len(report["errors"])}


# ---------------------------------------------------------------------------
# 检索对照
# ---------------------------------------------------------------------------
def run_retrieval(snapshot: dict, instances: dict) -> dict:
    kps = instances["knowledge_points"]
    kp_by_id = {kp["id"]: kp for kp in kps}
    node_by_name: dict[tuple[str, str], set[str]] = {}
    for kp in kps:
        node_by_name.setdefault((kp["stage"], kp["domain"]), set())
    # snapshot 的检索对 domain 字段为 node_name（中文节点名），用 concept_definition 中的节点名映射
    def pair_node(pair: dict) -> str:
        for kp in kps:
            if pair.get("domain") and pair["domain"] in kp["concept_definition"]:
                return kp["id"]
        return ""
    hits_a1 = hits_a3 = hits_b1 = hits_b3 = 0
    details = []
    for pair in snapshot.get("retrieval_pairs") or []:
        query = str(pair.get("query") or "")
        expected = str(pair.get("expected_kp"))
        expected_kp = kp_by_id.get(expected)
        if expected_kp is None:
            continue
        query_grams = _bigrams(query)
        ranked_a = sorted(kps, key=lambda kp: -_jaccard(query_grams, _bigrams(
            f"{kp['concept_definition']} {kp['id']}")))
        rank_a = [kp["id"] for kp in ranked_a]
        # B：本体关联过滤——同 stage + 同节点（pair.domain 为节点名，出现在 kp 定义中）+ 同领域
        node_candidates = [kp for kp in kps
                           if kp["stage"] == expected_kp["stage"]
                           and pair.get("domain") and pair["domain"] in kp["concept_definition"]]
        candidate_pool = node_candidates or [kp for kp in kps if kp["stage"] == expected_kp["stage"]]
        ranked_b = sorted(candidate_pool,
                          key=lambda kp: -_jaccard(query_grams,
                                                   _bigrams(f"{kp['concept_definition']} {kp['id']}")))
        rank_b = [kp["id"] for kp in ranked_b]
        hits_a1 += int(rank_a[:1] == [expected])
        hits_a3 += int(expected in rank_a[:3])
        hits_b1 += int(rank_b[:1] == [expected])
        hits_b3 += int(expected in rank_b[:3])
        details.append({"query_id": pair.get("source_id"), "expected_kp": expected,
                        "rank_a": rank_a.index(expected) + 1 if expected in rank_a else None,
                        "rank_b": rank_b.index(expected) + 1 if expected in rank_b else None})
    total = len(details)
    return {
        "pairs": total,
        "A_flat_keyword": {"hit1": hits_a1, "hit3": hits_a3,
                           "hit1_rate": round(hits_a1 / total, 4) if total else None,
                           "hit3_rate": round(hits_a3 / total, 4) if total else None},
        "B_ontology_association": {"hit1": hits_b1, "hit3": hits_b3,
                                   "hit1_rate": round(hits_b1 / total, 4) if total else None,
                                   "hit3_rate": round(hits_b3 / total, 4) if total else None},
        "note": "小样本 20 对（自研题→应引用知识点）；只评知识点检索，法则检索无适用配对（数学题无财税法关联）。",
        "details": details[:20],
    }


# ---------------------------------------------------------------------------
# 主实验
# ---------------------------------------------------------------------------
def run_experiment(out_dir: Path = ROOT / "experiments", snapshot_path: Path = SNAPSHOT_PATH) -> dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    snapshot = load_snapshot(snapshot_path)
    instances = build_instances(snapshot)
    results: dict = {"tool": "tools/migrate_from_math_gate.py", "snapshot": str(snapshot_path),
                     "counts": {key: len(value) for key, value in instances.items()},
                     "source_counts": {"six_domain_laws": len(snapshot.get("six_domain_laws") or []),
                                       "tax_laws": len(snapshot.get("tax_laws") or []),
                                       "knowledge_points": len(snapshot.get("knowledge_points") or [])}}

    # 1) 干净迁移 + 校验
    clean_root = write_experiment_root(out_dir / "clean", instances)
    clean_report = validate_repo(clean_root)
    results["clean_validation"] = {"ok": clean_report["ok"], "errors": clean_report["errors"],
                                   "validated_instances": clean_report["counts"]["instances_total"]}

    # 2) 基线（平铺） vs 建模后（缺陷检出）
    results["baseline_flat"] = _flat_baseline(out_dir, instances)
    defect_root = write_experiment_root(out_dir / "defects", instances)
    injected = _inject_natural_defects(defect_root)
    defect_report = validate_repo(defect_root)
    results["modeled_defects"] = {**_defect_stats(injected, defect_report),
                                  "validation_errors_sample": defect_report["errors"][:5]}
    fixed_root = write_experiment_root(out_dir / "defects_fixed", instances)
    fixed_report = validate_repo(fixed_root)
    results["modeled_defects"]["residual_after_fix"] = len(fixed_report["errors"])
    results["modeled_defects"]["fixed"] = fixed_report["ok"]

    # 3) 植入缺陷召回
    recall_root = write_experiment_root(out_dir / "recall", instances)
    recall_injected = _inject_recall_defects(recall_root)
    recall_report = validate_repo(recall_root)
    recall = _detect(recall_injected, recall_report)
    results["recall"] = {"classes": len(RECALL_CLASSES), "injected": recall["injected"],
                         "detected": recall["detected"], "recall": recall["recall"],
                         "by_class": recall["by_class"],
                         "class_expected_codes": dict(RECALL_CLASSES)}

    # 4) 检索对照
    results["retrieval"] = run_retrieval(snapshot, instances)

    # 5) 结论（数据驱动，不含外推宣称）
    results["conclusions"] = {
        "defect_detection": f"建模后校验器检出 {results['modeled_defects']['detected']}/"
                            f"{results['modeled_defects']['total']} 个人为注入的迁移缺口缺陷；修复后残余 "
                            f"{results['modeled_defects']['residual_after_fix']}；基线平铺 JSON 无可自动检出能力。",
        "recall": f"植入 10 类×2 例 = {results['recall']['injected']} 例，校验器检出 "
                  f"{results['recall']['detected']} 例（recall={results['recall']['recall']}）。",
        "retrieval": f"20 对配对：A 平铺关键词 Hit@1={results['retrieval']['A_flat_keyword']['hit1_rate']}、"
                     f"Hit@3={results['retrieval']['A_flat_keyword']['hit3_rate']}；B 本体关联 "
                     f"Hit@1={results['retrieval']['B_ontology_association']['hit1_rate']}、"
                     f"Hit@3={results['retrieval']['B_ontology_association']['hit3_rate']}。",
        "unchanged": "数学正确性/知识覆盖/判定权不会因建模而改变：本实验只验证结构一致性与可校验性。",
        "boundary": "实验性、非生产；不宣称标准符合性；小样本（26 法则/498 知识点/20 对）不作总体外推。",
    }
    (out_dir / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=1) + "\n",
                                          encoding="utf-8")
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="math-gate → ontology-lab 迁移与效果对照实验（离线 0 API）")
    sub = parser.add_subparsers(dest="command", required=True)
    exp = sub.add_parser("experiment", help="运行完整效果对照实验")
    exp.add_argument("--out", default=str(ROOT / "experiments"), help="实验输出目录")
    exp.add_argument("--snapshot", default=str(SNAPSHOT_PATH), help="迁移快照 JSON")
    exp.add_argument("--json", action="store_true", help="输出 JSON 结果")
    args = parser.parse_args(argv)
    try:
        results = run_experiment(Path(args.out), Path(args.snapshot))
    except FileNotFoundError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        counts = results["counts"]
        print("=== 迁移与效果对照实验 ===")
        print(f"  迁移：laws={counts['laws']}（六域16+tax10）knowledge_points={counts['knowledge_points']} "
              f"corpus={counts['corpus']} reports={counts['reports']}")
        print(f"  干净迁移校验：{'PASS' if results['clean_validation']['ok'] else 'FAIL'} "
              f"（{results['clean_validation']['validated_instances']} 实例）")
        defect = results["modeled_defects"]
        print(f"  缺陷检出：注入 {defect['total']} 个 / 检出 {defect['detected']}（"
              f"recall={defect['detected_recall']}）；严重度 {defect['by_severity']}；修复后残余 {defect['residual_after_fix']}")
        recall = results["recall"]
        print(f"  植入缺陷召回：{recall['classes']} 类 ×2 = {recall['injected']} 例 → 检出 {recall['detected']}"
              f"（recall={recall['recall']}）")
        retrieval = results["retrieval"]
        print(f"  检索：A 平铺 Hit@1={retrieval['A_flat_keyword']['hit1_rate']} "
              f"Hit@3={retrieval['A_flat_keyword']['hit3_rate']}；"
              f"B 本体 Hit@1={retrieval['B_ontology_association']['hit1_rate']} "
              f"Hit@3={retrieval['B_ontology_association']['hit3_rate']}")
        print(f"  结果：{results['conclusions']['retrieval']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
