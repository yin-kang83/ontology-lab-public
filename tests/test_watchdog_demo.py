# -*- coding: utf-8 -*-
"""Watchdog 演示测试（task-135）：四决策分支、REVIEW≠BLOCK、fail-closed 不抛异常、
规则校验、审计 JSONL 字段/hash 链/append-only、无网络、边界声明。全部离线。"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = REPO_ROOT / "examples"
for candidate in (EXAMPLES, REPO_ROOT / "tools", REPO_ROOT):
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

import watchdog_demo as W  # noqa: E402


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    out = tmp_path_factory.mktemp("watchdog")
    return W.run_demo(audit_path=out / "audit.jsonl", fresh=True), out / "audit.jsonl"


def test_demo_examples_cover_four_decisions(demo):
    summary, _ = demo
    assert summary["total"] == 16
    for decision in W.DECISIONS:
        assert summary["counts"][decision] >= 4, decision
    assert summary["all_expected_match"] is True
    for item in summary["results"]:
        assert item["decision"] in W.DECISIONS
        assert item["match"] is True


def test_review_is_not_block(demo):
    summary, _ = demo
    by_case = {item["case_id"]: item for item in summary["results"]}
    assert by_case["REVIEW-01"]["decision"] == "REVIEW"
    assert "insufficient_info" in by_case["REVIEW-01"]["reason_codes"]
    assert by_case["BLOCK-02"]["decision"] == "BLOCK"
    assert "assertion_mismatch" in by_case["BLOCK-02"]["reason_codes"]
    # REVIEW 场景不得混成 BLOCK（反之亦然）
    assert by_case["REVIEW-01"]["decision"] != "BLOCK"
    assert by_case["BLOCK-01"]["decision"] != "REVIEW"


def test_invalid_rule_blocks_not_raises(demo):
    summary, _ = demo
    by_case = {item["case_id"]: item for item in summary["results"]}
    assert by_case["BLOCK-01"]["decision"] == "BLOCK"
    assert "rule_schema" in by_case["BLOCK-01"]["reason_codes"]


def test_unregistered_rule_version_blocks():
    context = W.load_context()
    rule = copy.deepcopy(context["rules"][0])
    rule["ontology_version"] = "onto-1999.01"
    checked = W.validate_rule(rule, context)
    assert checked["ok"] is False
    assert any(error["code"] == "rule_version_unregistered" for error in checked["errors"])
    case = {"case_id": "X", "facts": {"sales": 1, "vat_rate": 0.1, "input_credit": 0},
            "fact_meta": {"confidence": 0.9}, "assertion": {"expected": 0, "tolerance": 0}}
    result = W.evaluate(rule, case, context)
    assert result["decision"] == "BLOCK"


def test_fail_closed_internal_error_blocks_without_raising(monkeypatch):
    context = W.load_context()
    rule = context["rules"][0]
    case = {"case_id": "X", "facts": {"sales": 1, "vat_rate": 0.1, "input_credit": 0},
            "fact_meta": {"confidence": 0.9}, "assertion": {"expected": 0, "tolerance": 0}}

    def boom(*args, **kwargs):
        raise RuntimeError("injected")

    monkeypatch.setattr(W, "compute", boom)
    result = W.evaluate(rule, case, context)  # 不得向外抛异常
    assert result["decision"] == "BLOCK"
    assert result["reason_codes"] == ["internal_error"]


def test_audit_jsonl_fields_and_hash_chain(demo):
    _, audit_path = demo
    lines = [json.loads(line) for line in audit_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(lines) == 16
    required = {"schema_version", "tool", "tool_version", "ai_generated", "decision", "reason_codes",
                "evidence", "review_required", "disclaimer", "prev", "audit_id", "ts"}
    for record in lines:
        assert required <= set(record)
        assert record["schema_version"] == "watchdog-audit/1"
        assert record["decision"] in W.DECISIONS
    assert lines[0]["prev"] == "genesis"
    for previous, current in zip(lines, lines[1:]):
        assert current["prev"] == previous["audit_id"]


def test_audit_append_semantics(tmp_path):
    path = tmp_path / "audit.jsonl"
    log = W.AuditLog(path)
    first = log.append({"case_id": "A", "decision": "ALLOW"})
    second = log.append({"case_id": "B", "decision": "REVIEW"})
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert len(lines) == 2
    assert lines[0]["audit_id"] == first["audit_id"]
    assert lines[1]["prev"] == first["audit_id"]
    assert lines[1]["audit_id"] == second["audit_id"]


def test_pii_and_forbidden_usage_block(demo):
    summary, _ = demo
    by_case = {item["case_id"]: item for item in summary["results"]}
    assert "policy_sensitive_data" in by_case["BLOCK-03"]["reason_codes"]
    assert "policy_forbidden_use" in by_case["BLOCK-04"]["reason_codes"]


def test_demo_has_disclaimer_and_simplified_rules():
    assert "不构成税务" in W.DISCLAIMER
    assert "非生产" in W.DISCLAIMER
    context = W.load_context()
    for rule in context["rules"]:
        notes = str(rule.get("notes") or "")
        assert ("教学示例" in notes) or ("故意非法" in notes), rule.get("law_id")
    facts = context["cases"]
    assert len({case["expected_decision"] for case in facts}) == 4


def test_no_network_imports_and_cli_json(monkeypatch, capsys):
    source = (EXAMPLES / "watchdog_demo.py").read_text(encoding="utf-8")
    for forbidden in ("import requests", "import urllib", "import socket", "http.client", "openai"):
        assert forbidden not in source
    code = W.main(["--no-audit", "--json"])
    assert code == 0
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["total"] == 16
    assert payload["all_expected_match"] is True
