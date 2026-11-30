#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Watchdog 演示（task-135）：T-box 规则校验 A-box 抽取事实 → fail-closed 四决策 + 审计 JSONL。

**规范化演示**（非生产、非税务/会计/法律意见）：
- **T-box**：`examples/rules/simple_rules.json` 的规则定义（同构 `schema/domain_law.schema.json`；
  简化教学示例，明显简化，不可用于真实业务）；
- **A-box**：`examples/facts/facts_cases.json` 的模拟 LLM 抽取事实；
- **Watchdog**：调 `tools/validate_instances.py` 的 JSON Schema 校验 + registry 版本/命名空间检查 +
  规则断言（计算比对），按 **fail-closed 四决策** 输出：
  - `ALLOW`：全部通过、无警告；
  - `ALLOW_WITH_WARNING`：通过但存在需提示的弱证据/容差/简化规则；
  - `REVIEW`：**无法判定**（信息不足、unknown 证据、低置信抽取、容差未给、无断言）→ 人工复核；
  - `BLOCK`：**明确违反**（规则非法/版本未注册/断言不符/禁止用途/敏感数据）；
  - REVIEW 与 BLOCK 严格区分，不得混用；**任何内部异常都被捕获并记 BLOCK（internal_error）**，
    不向外抛异常（fail-closed）。
- **审计**：append-only JSONL（`examples/out/watchdog_audit.jsonl`，含简易 hash 链 prev/audit_id），
  记录决策、原因码、证据、规则版本与事实哈希。审计记录是演示数据，不入公开数据。

用法（仓库根目录）：
    python examples/watchdog_demo.py                 # 跑全部 16 个示例，打印决策表 + 写审计
    python examples/watchdog_demo.py --json          # JSON 输出
    python examples/watchdog_demo.py --no-audit      # 不写审计文件
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from validate_instances import load_json, validate_jsonschema  # noqa: E402

RULES_PATH = ROOT / "examples" / "rules" / "simple_rules.json"
FACTS_PATH = ROOT / "examples" / "facts" / "facts_cases.json"
AUDIT_PATH = ROOT / "examples" / "out" / "watchdog_audit.jsonl"
SCHEMA_PATH = ROOT / "schema" / "domain_law.schema.json"
REGISTRY_PATH = ROOT / "schema" / "registry.json"
TOOL_VERSION = "watchdog-demo/1.0 (ontology-lab; experimental; non-production)"
DISCLAIMER = ("简化教学示例，非生产，不构成税务/会计/法律意见；不宣称任何标准符合性；"
              "规则/事实均为演示占位。")
DECISIONS = ("ALLOW", "ALLOW_WITH_WARNING", "REVIEW", "BLOCK")
CONFIDENCE_REVIEW = 0.4
CONFIDENCE_WARNING = 0.7
PII_PATTERNS = {
    "id_card": re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)"),
    "api_key": re.compile(r"sk-[A-Za-z0-9]{16,}"),
    "phone": re.compile(r"(?<![A-Za-z0-9.])1[3-9]\d{9}(?![A-Za-z0-9.])"),
}
FORBIDDEN_FLAGS = ("requires_real_tax_advice", "pii", "secret", "unauthorized_use")


# ---------------------------------------------------------------------------
# T-box 规则校验（复用 validate_instances 的 JSON Schema 子集 + registry）
# ---------------------------------------------------------------------------
def load_context(rules_path: Path = RULES_PATH, facts_path: Path = FACTS_PATH) -> dict:
    rules_payload = load_json(Path(rules_path))
    facts_payload = load_json(Path(facts_path))
    if not isinstance(rules_payload, dict) or "rules" not in rules_payload:
        raise ValueError(f"规则文件非法：{rules_path}")
    if not isinstance(facts_payload, dict) or "cases" not in facts_payload:
        raise ValueError(f"事实文件非法：{facts_path}")
    schema = load_json(SCHEMA_PATH)
    registry = load_json(REGISTRY_PATH)
    return {"rules": rules_payload["rules"], "cases": facts_payload["cases"],
            "meta": {"rules": rules_payload.get("_meta", {}), "facts": facts_payload.get("_meta", {})},
            "schema": schema, "registry": registry}


def validate_rule(rule: dict, context: dict) -> dict:
    """校验 T-box 规则：JSON Schema + registry（版本/命名空间）。返回 {ok, errors}。"""
    errors = []
    for issue in validate_jsonschema(rule, context["schema"], path="rule", root=context["schema"]):
        errors.append({"code": "rule_schema", "message": issue["message"]})
    registry = context["registry"]
    versions = {entry.get("ontology_version") for entry in registry.get("versions") or []}
    if rule.get("ontology_version") not in versions:
        errors.append({"code": "rule_version_unregistered",
                       "message": f"ontology_version {rule.get('ontology_version')!r} 未在 registry 注册"})
    if rule.get("namespace") not in (registry.get("namespaces") or []):
        errors.append({"code": "rule_namespace_unregistered",
                       "message": f"namespace {rule.get('namespace')!r} 未在 registry 注册"})
    law_id = str(rule.get("law_id") or "")
    namespace = str(rule.get("namespace") or "")
    if not law_id.startswith(namespace + "."):
        errors.append({"code": "rule_namespace_mismatch",
                       "message": f"law_id {law_id!r} 不以 namespace {namespace!r} 为前缀"})
    return {"ok": not errors, "errors": errors}


# ---------------------------------------------------------------------------
# 规则计算（简化教学示例；只用于演示断言）
# ---------------------------------------------------------------------------
def compute(law_id: str, facts: dict) -> float | None:
    if law_id == "demo.tax.law.simplified_vat":
        return max(0.0, float(facts["sales"]) * float(facts["vat_rate"]) - float(facts["input_credit"]))
    if law_id == "demo.finance.law.simplified_depreciation":
        life = float(facts["useful_life"])
        if life <= 0:
            raise ValueError("useful_life 必须 > 0")
        return (float(facts["cost"]) - float(facts["salvage"])) / life
    if law_id == "demo.tax.law.simplified_tolerance":
        return float(facts["income"]) * float(facts["estimated_rate"])
    if law_id == "demo.tax.law.unknown_boundary":
        return None
    raise ValueError(f"未实现的计算规则：{law_id}")


def _has_pii(facts: dict) -> list[str]:
    text = json.dumps(facts, ensure_ascii=False)
    return [name for name, pattern in PII_PATTERNS.items() if pattern.search(text)]


def decide(rule: dict, case: dict, context: dict) -> dict:
    """fail-closed 四决策。返回 {decision, reason_codes, evidence, warnings}。"""
    reasons: list[str] = []
    warnings: list[str] = []
    evidence: dict = {"case_id": case.get("case_id"), "rule_id": rule.get("law_id"),
                      "rule_version": rule.get("ontology_version"),
                      "evidence_level": rule.get("evidence_level")}

    # 1) T-box 规则校验（非法 → BLOCK）
    rule_check = validate_rule(rule, context)
    evidence["rule_schema_ok"] = rule_check["ok"]
    if not rule_check["ok"]:
        reasons.extend(error["code"] for error in rule_check["errors"])
        evidence["rule_errors"] = rule_check["errors"]
        return {"decision": "BLOCK", "reason_codes": reasons, "evidence": evidence, "warnings": warnings}

    facts = case.get("facts") or {}
    fact_meta = case.get("fact_meta") or {}
    confidence = float(fact_meta.get("confidence", 0.0))
    evidence["confidence"] = confidence
    evidence["facts_sha256"] = hashlib.sha256(
        json.dumps(facts, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()

    # 2) 禁止用途/敏感数据（明确违反 → BLOCK）
    if any(flag in fact_meta for flag in FORBIDDEN_FLAGS):
        reasons.append("policy_forbidden_use")
    pii = _has_pii(facts)
    if pii:
        reasons.append("policy_sensitive_data")
        evidence["pii_types"] = pii
    if reasons:
        return {"decision": "BLOCK", "reason_codes": reasons, "evidence": evidence, "warnings": warnings}

    # 3) 事实结构/必填输入（信息不足 → REVIEW；结构非法 → BLOCK）
    if not isinstance(facts, dict):
        return {"decision": "BLOCK", "reason_codes": ["fact_invalid"],
                "evidence": evidence, "warnings": warnings}
    missing = [param["name"] for param in rule.get("params") or []
               if (facts.get(param["name"]) is None and param.get("required"))]
    if missing:
        evidence["missing_inputs"] = missing
        return {"decision": "REVIEW", "reason_codes": ["insufficient_info"],
                "evidence": evidence, "warnings": warnings}

    # 4) 证据等级/置信/容差/断言（无法判定 → REVIEW）
    if str(rule.get("evidence_level")) == "unknown":
        return {"decision": "REVIEW", "reason_codes": ["unknown_evidence"],
                "evidence": evidence, "warnings": warnings}
    if confidence < CONFIDENCE_REVIEW:
        return {"decision": "REVIEW", "reason_codes": ["low_confidence_extraction"],
                "evidence": evidence, "warnings": warnings}
    assertion = case.get("assertion") or {}
    expected = assertion.get("expected")
    tolerance = assertion.get("tolerance")
    if expected is None:
        return {"decision": "REVIEW", "reason_codes": ["no_assertion"],
                "evidence": evidence, "warnings": warnings}
    if str(rule.get("evidence_level")) == "C" and tolerance is None:
        return {"decision": "REVIEW", "reason_codes": ["missing_tolerance"],
                "evidence": evidence, "warnings": warnings}

    # 5) 断言计算（不符 → BLOCK）
    try:
        computed = compute(str(rule.get("law_id")), facts)
    except (KeyError, TypeError, ValueError) as exc:
        evidence["compute_error"] = f"{type(exc).__name__}: {exc}"
        return {"decision": "REVIEW", "reason_codes": ["compute_unavailable"],
                "evidence": evidence, "warnings": warnings}
    evidence["computed"] = computed
    evidence["expected"] = expected
    evidence["tolerance"] = tolerance
    if computed is None:
        return {"decision": "REVIEW", "reason_codes": ["no_computable_result"],
                "evidence": evidence, "warnings": warnings}
    allowed = abs(float(computed) - float(expected))
    limit = (float(tolerance) if tolerance is not None else 0.0) * max(1.0, abs(float(expected)))
    evidence["abs_diff"] = round(allowed, 8)
    evidence["limit"] = round(limit, 8)
    if allowed > limit + 1e-12:
        return {"decision": "BLOCK", "reason_codes": ["assertion_mismatch"],
                "evidence": evidence, "warnings": warnings}

    # 6) 通过 → 是否有需提示的警告
    if str(rule.get("evidence_level")) == "C":
        warnings.append("tolerance_used")
    if confidence < CONFIDENCE_WARNING:
        warnings.append("low_confidence_extraction")
    if fact_meta.get("simplified_rule"):
        warnings.append("simplified_rule")
    decision = "ALLOW_WITH_WARNING" if warnings else "ALLOW"
    return {"decision": decision, "reason_codes": list(reasons), "evidence": evidence,
            "warnings": warnings}


def evaluate(rule: dict, case: dict, context: dict) -> dict:
    """对单个案例执行 fail-closed 决策（任何内部异常 → BLOCK internal_error，不向外抛）。"""
    try:
        result = decide(rule, case, context)
    except Exception as exc:  # noqa: BLE001 — fail-closed：审计化，不冒泡
        result = {"decision": "BLOCK", "reason_codes": ["internal_error"],
                  "evidence": {"case_id": case.get("case_id"), "exception": type(exc).__name__},
                  "warnings": []}
    result["reason_codes"] = list(dict.fromkeys(result.get("reason_codes") or []))
    result["disclaimer"] = DISCLAIMER
    result["decision"] = result["decision"] if result["decision"] in DECISIONS else "BLOCK"
    return result


# ---------------------------------------------------------------------------
# 审计（append-only JSONL + 简易 hash 链）
# ---------------------------------------------------------------------------
class AuditLog:
    def __init__(self, path: Path, fresh: bool = False):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if fresh and self.path.exists():
            self.path.write_text("", encoding="utf-8")
        self.prev_hash = "genesis"

    def append(self, record: dict) -> dict:
        payload = dict(record)
        payload.setdefault("ts", datetime.now(timezone.utc).isoformat())
        payload["schema_version"] = "watchdog-audit/1"
        payload["tool"] = "examples/watchdog_demo.py"
        payload["tool_version"] = TOOL_VERSION
        payload["ai_generated"] = {"is_ai_generated": True,
                                   "marker": "本审计为 ontology-lab 演示（AI 辅助生成标识示例）"}
        payload["disclaimer"] = DISCLAIMER
        payload["review_required"] = payload.get("decision") in ("REVIEW", "BLOCK")
        payload["prev"] = self.prev_hash
        body = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        payload["audit_id"] = "sha256:" + hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]
        self.prev_hash = payload["audit_id"]
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
        return payload


# ---------------------------------------------------------------------------
# 演示主流程
# ---------------------------------------------------------------------------
def run_demo(rules_path: Path = RULES_PATH, facts_path: Path = FACTS_PATH,
             audit_path: Path | None = AUDIT_PATH, fresh: bool = True) -> dict:
    context = load_context(rules_path, facts_path)
    rules = {rule.get("law_id"): rule for rule in context["rules"]}
    audit = AuditLog(audit_path, fresh=fresh) if audit_path else None
    results = []
    for case in context["cases"]:
        rule = rules.get(case.get("rule_id"))
        if rule is None:
            result = {"decision": "BLOCK", "reason_codes": ["rule_not_found"],
                      "evidence": {"case_id": case.get("case_id")}, "warnings": [],
                      "disclaimer": DISCLAIMER}
        else:
            result = evaluate(rule, case, context)
        result["case_id"] = case.get("case_id")
        result["rule_id"] = case.get("rule_id")
        result["expected_decision"] = case.get("expected_decision")
        result["match"] = result["decision"] == case.get("expected_decision")
        if audit:
            audit.append({"case_id": result["case_id"], "rule_id": result["rule_id"],
                          "decision": result["decision"], "reason_codes": result["reason_codes"],
                          "evidence": result["evidence"], "warnings": result["warnings"]})
        results.append(result)
    counts = {decision: sum(1 for item in results if item["decision"] == decision)
              for decision in DECISIONS}
    return {"results": results, "counts": counts,
            "total": len(results), "all_expected_match": all(item["match"] for item in results),
            "audit_path": str(audit_path) if audit else None}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ontology-lab Watchdog 演示（fail-closed 四决策；非生产）")
    parser.add_argument("--rules", default=str(RULES_PATH), help="T-box 规则 JSON")
    parser.add_argument("--facts", default=str(FACTS_PATH), help="A-box 事实用例 JSON")
    parser.add_argument("--audit", default=str(AUDIT_PATH), help="审计 JSONL 路径（append-only 演示）")
    parser.add_argument("--no-audit", action="store_true", help="不写审计文件")
    parser.add_argument("--json", action="store_true", help="JSON 输出")
    args = parser.parse_args(argv)
    try:
        summary = run_demo(Path(args.rules), Path(args.facts),
                           None if args.no_audit else Path(args.audit), fresh=True)
    except ValueError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print("=== Watchdog 演示（T-box 校验 A-box；fail-closed；非生产/非税务建议）===")
        for item in summary["results"]:
            mark = "OK" if item["match"] else "MISMATCH"
            print(f"  [{item['decision']:<18}] {item['case_id']} ({item['rule_id']}) "
                  f"reasons={item['reason_codes']} warnings={item['warnings']} {mark}")
        print(f"  决策计数：{summary['counts']}；期望全部匹配：{summary['all_expected_match']}")
        if summary["audit_path"]:
            print(f"  审计（append-only JSONL）：{summary['audit_path']}")
        print(f"  边界：{DISCLAIMER}")
    return 0 if summary["all_expected_match"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
