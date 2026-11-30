# -*- coding: utf-8 -*-
"""ontology-lab 校验器测试（task-133）：正例 + 各类反例（版本/命名空间/悬空引用/实例当 schema/
schema 写入实例值/schema 混入 instances/重复 id/缺字段/未知文件/CLI 退出码）。全部离线。"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOLS = REPO_ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from validate_instances import main, validate_repo  # noqa: E402


def copy_repo(tmp_path: Path) -> Path:
    target = tmp_path / "ontology-lab"
    shutil.copytree(REPO_ROOT, target,
                    ignore=shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache",
                                                  "experiments", "data", "var"))
    return target


def patch_json(path: Path, mutator) -> None:
    payload = json.loads(path.read_text(encoding="utf-8"))
    mutator(payload)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")


def codes(report: dict) -> set[str]:
    return {error["code"] for error in report["errors"]}


# 1) 正例
def test_valid_repo_passes():
    report = validate_repo(REPO_ROOT)
    assert report["ok"] is True
    assert report["counts"]["schemas"] == 4
    assert report["counts"]["laws"] == 3
    assert report["counts"]["knowledge_points"] == 5
    assert report["counts"]["corpus"] == 2
    assert report["counts"]["reports"] == 1
    assert report["errors"] == []


# 2) 缺必填字段 → schema 错误
def test_missing_required_field_fails(tmp_path):
    repo = copy_repo(tmp_path)
    patch_json(repo / "instances/laws/law_depreciation.json", lambda p: p.pop("formula"))
    report = validate_repo(repo)
    assert report["ok"] is False
    assert "schema" in codes(report)


# 3) ontology_version 未注册
def test_unknown_ontology_version_fails(tmp_path):
    repo = copy_repo(tmp_path)
    patch_json(repo / "instances/knowledge_points/kp_wacc.json",
               lambda p: p.update(ontology_version="onto-1999.01"))
    report = validate_repo(repo)
    assert "version_unknown" in codes(report)


# 4) namespace 未注册
def test_unregistered_namespace_fails(tmp_path):
    repo = copy_repo(tmp_path)
    patch_json(repo / "instances/laws/law_wacc.json",
               lambda p: (p.update(namespace="demo.unknown"),
                          p.update(law_id="demo.unknown.law.wacc")))
    report = validate_repo(repo)
    assert "namespace_unregistered" in codes(report)


# 5) 命名空间与 id 前缀不一致
def test_namespace_prefix_mismatch_fails(tmp_path):
    repo = copy_repo(tmp_path)
    patch_json(repo / "instances/laws/law_wacc.json",
               lambda p: p.update(law_id="other.ns.law.wacc"))
    report = validate_repo(repo)
    assert "namespace_mismatch" in codes(report)


# 6) 报告引用悬空
def test_dangling_report_reference_fails(tmp_path):
    repo = copy_repo(tmp_path)
    patch_json(repo / "instances/reports/report_demo_01.json",
               lambda p: p["references"]["laws"].append("demo.finance.law.missing"))
    report = validate_repo(repo)
    assert "dangling_ref" in codes(report)


# 7) 知识点引用悬空
def test_dangling_prerequisite_fails(tmp_path):
    repo = copy_repo(tmp_path)
    patch_json(repo / "instances/knowledge_points/kp_wacc.json",
               lambda p: p["prerequisites"].append("demo.finance.kp.missing"))
    report = validate_repo(repo)
    assert "dangling_ref" in codes(report)


# 8) 实例当 schema（实例混入 schema 关键字）
def test_instance_looks_like_schema_fails(tmp_path):
    repo = copy_repo(tmp_path)
    patch_json(repo / "instances/laws/law_depreciation.json",
               lambda p: p.update({"$schema": "https://json-schema.org/draft/2020-12/schema"}))
    report = validate_repo(repo)
    assert "instance_looks_like_schema" in codes(report)


# 9) schema 文件混入 instances 目录
def test_schema_in_instances_fails(tmp_path):
    repo = copy_repo(tmp_path)
    shutil.copy(repo / "schema/domain_law.schema.json", repo / "instances/laws/domain_law.schema.json")
    report = validate_repo(repo)
    assert "schema_in_instances" in codes(report)


# 10) schema 把具体法则值写进定义
def test_schema_encodes_instance_value_fails(tmp_path):
    repo = copy_repo(tmp_path)
    patch_json(repo / "schema/domain_law.schema.json",
               lambda p: p["properties"].update({"law_id": {"const": "demo.finance.law.depreciation"}}))
    report = validate_repo(repo)
    assert "schema_encodes_instance_value" in codes(report)


# 11) schema 版本未注册（变更需注册表）
def test_schema_version_unregistered_fails(tmp_path):
    repo = copy_repo(tmp_path)
    patch_json(repo / "schema/domain_law.schema.json", lambda p: p.update({"x-schema-version": "9.9.9"}))
    report = validate_repo(repo)
    assert "schema_version_unregistered" in codes(report)


# 12) 重复 id
def test_duplicate_id_fails(tmp_path):
    repo = copy_repo(tmp_path)
    source = repo / "instances/knowledge_points/kp_wacc.json"
    target = repo / "instances/knowledge_points/kp_wacc_copy.json"
    target.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    report = validate_repo(repo)
    assert "duplicate_id" in codes(report)


# 13) instances 目录出现非 JSON 文件
def test_unexpected_file_fails(tmp_path):
    repo = copy_repo(tmp_path)
    (repo / "instances/notes.txt").write_text("stray file", encoding="utf-8")
    report = validate_repo(repo)
    assert "unexpected_file" in codes(report)


# 14) 报告缺 AI 标识（REPORT-SPEC 最小子集）
def test_report_missing_ai_generated_fails(tmp_path):
    repo = copy_repo(tmp_path)
    patch_json(repo / "instances/reports/report_demo_01.json", lambda p: p.pop("ai_generated"))
    report = validate_repo(repo)
    assert "schema" in codes(report)


# 15) registry 当前版本未登记
def test_registry_invalid_fails(tmp_path):
    repo = copy_repo(tmp_path)
    patch_json(repo / "schema/registry.json", lambda p: p.update({"ontology_version": "onto-2099.01"}))
    report = validate_repo(repo)
    assert "registry_structure" in codes(report)


# 16) CLI 退出码：正例 0，反例 1
def test_cli_exit_codes(tmp_path, capsys):
    assert main(["--root", str(REPO_ROOT), "--json"]) == 0
    capsys.readouterr()  # 丢弃第一次 CLI 的 stdout（两次调用共用一个 capture）
    repo = copy_repo(tmp_path)
    patch_json(repo / "instances/laws/law_depreciation.json", lambda p: p.pop("formula"))
    assert main(["--root", str(repo), "--json"]) == 1
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["ok"] is False


# 17) 语料元数据不得含题干/正文
def test_corpus_metadata_with_stem_fails(tmp_path):
    repo = copy_repo(tmp_path)
    patch_json(repo / "instances/corpus/corpus_notes01.json",
               lambda p: p.update({"problem": "不应出现的题干"}))
    report = validate_repo(repo)
    assert "schema" in codes(report)
