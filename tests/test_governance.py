# -*- coding: utf-8 -*-
"""ontology-lab 治理 P0/P1 测试（task-154）：registry 强制 / 实例版本引用 / 发布检查 /
健康度指标 / 治理 checklist / RFC / 反馈闭环 / P2 TODO / 目录分离。全部离线。"""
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

import governance_check  # noqa: E402
import health_metrics  # noqa: E402
import release_check  # noqa: E402
from validate_instances import validate_repo  # noqa: E402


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


# 1) P0：校验器 + registry schema + 四 schema
def test_validator_and_registry_schema_pass():
    report = validate_repo(REPO_ROOT)
    assert report["ok"] is True
    assert report["counts"]["schemas"] == 4
    assert report["counts"]["instances_total"] == 11
    assert (REPO_ROOT / "schema/registry.schema.json").is_file()
    assert validate_repo(REPO_ROOT)["checks"] and "instance_ontology_ref" in report["checks"]


# 2) P0：实例必须带 ontology_ref
def test_instance_missing_ontology_ref_fails(tmp_path):
    repo = copy_repo(tmp_path)
    patch_json(repo / "instances/laws/law_depreciation.json", lambda p: p.pop("ontology_ref"))
    report = validate_repo(repo)
    assert "ontology_ref_missing" in {e["code"] for e in report["errors"]}


def test_instance_unknown_ontology_ref_version_fails(tmp_path):
    repo = copy_repo(tmp_path)
    patch_json(repo / "instances/knowledge_points/kp_wacc.json",
               lambda p: p["ontology_ref"].update(version="9.9.9"))
    report = validate_repo(repo)
    assert "ontology_ref_version_mismatch" in {e["code"] for e in report["errors"]}


# 3) P0/P1：发布检查
def test_release_check_passes():
    result = release_check.run(REPO_ROOT)
    assert result["ok"] is True
    ids = {item["id"] for item in result["checks"]}
    assert {"R1_registry_loaded", "R3_ontology_version", "R6_instance_refs",
            "R7_validator", "R8_changelog", "R9_separation"} <= ids


def test_release_check_bad_ontology_version(tmp_path):
    repo = copy_repo(tmp_path)
    patch_json(repo / "schema/registry.json", lambda p: p.update(ontology_version="v1"))
    assert release_check.run(repo)["ok"] is False


def test_release_check_schema_version_mismatch(tmp_path):
    repo = copy_repo(tmp_path)
    patch_json(repo / "schema/domain_law.schema.json", lambda p: p.update({"x-schema-version": "9.9.9"}))
    assert release_check.run(repo)["ok"] is False


def test_release_check_changelog_missing_current(tmp_path):
    repo = copy_repo(tmp_path)
    (repo / "CHANGELOG.md").write_text("# CHANGELOG\n\n暂无记录\n", encoding="utf-8")
    assert release_check.run(repo)["ok"] is False


def test_release_check_cli_exit_codes(tmp_path, capsys):
    assert release_check.main(["--root", str(REPO_ROOT), "--json"]) == 0
    capsys.readouterr()
    repo = copy_repo(tmp_path)
    patch_json(repo / "schema/registry.json", lambda p: p.update(ontology_version="")) 
    assert release_check.main(["--root", str(repo), "--json"]) == 1


# 4) P1：健康度指标
def test_health_metrics_baseline():
    metrics = health_metrics.compute(REPO_ROOT)
    dims = metrics["dimensions"]
    assert metrics["status"] in ("OK", "WARN")
    assert dims["structure"]["schema_count"] == 4
    assert dims["structure"]["instance_count"] == 11
    assert dims["semantic"]["version_ref_consistency"] == 1.0
    assert dims["quality"]["validation_pass"] is True
    assert dims["quality"]["validation_pass_rate"] == 1.0
    assert dims["consumption"]["status"] == "N/A"
    assert dims["ecosystem"]["status"] == "N/A"


def test_health_metrics_orphan_detection(tmp_path):
    repo = copy_repo(tmp_path)
    base = health_metrics.compute(repo)["dimensions"]["structure"]["orphan_instance_count"]
    source = repo / "instances/knowledge_points/kp_wacc.json"
    payload = json.loads(source.read_text(encoding="utf-8"))
    payload["id"] = "demo.finance.kp.orphan_probe"
    payload["prerequisites"] = []
    payload["laws"] = []
    (repo / "instances/knowledge_points/kp_orphan_probe.json").write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    metrics = health_metrics.compute(repo)
    assert metrics["dimensions"]["structure"]["orphan_instance_count"] == base + 1


def test_health_metrics_version_inconsistency(tmp_path):
    repo = copy_repo(tmp_path)
    patch_json(repo / "instances/laws/law_wacc.json",
               lambda p: p["ontology_ref"].update(version="9.9.9"))
    metrics = health_metrics.compute(repo)
    assert metrics["dimensions"]["semantic"]["version_ref_consistency"] < 1.0
    assert metrics["dimensions"]["quality"]["validation_pass"] is False


# 5) P1：治理检查清单脚本 / 文档
def test_governance_check_passes():
    result = governance_check.run(REPO_ROOT)
    assert result["ok"] is True
    ids = {item["id"] for item in result["checks"]}
    assert "G1_validator" in ids and "G8_separation" in ids


def test_governance_check_detects_missing_doc(tmp_path):
    repo = copy_repo(tmp_path)
    (repo / "docs/rfc/TEMPLATE.md").unlink()
    result = governance_check.run(repo)
    assert result["ok"] is False
    assert any(item["id"].startswith("G5_template") and item["status"] == "FAIL" for item in result["checks"])


def test_checklist_covers_three_phases():
    text = (REPO_ROOT / "docs/GOVERNANCE-CHECKLIST.md").read_text(encoding="utf-8")
    for phase in ("启动阶段", "构建阶段", "运营阶段"):
        assert phase in text
    assert "tools/release_check.py" in text


def test_rfc_template_sections():
    text = (REPO_ROOT / "docs/rfc/TEMPLATE.md").read_text(encoding="utf-8")
    for field in ("变更类型", "影响分析", "评审记录", "回滚方案"):
        assert field in text


def test_feedback_templates():
    doc = (REPO_ROOT / "docs/CONSUMER-FEEDBACK.md").read_text(encoding="utf-8")
    template = (REPO_ROOT / "docs/feedback/ISSUE-TEMPLATE.md").read_text(encoding="utf-8")
    assert "闭环" in doc and "SLA" in doc
    for field in ("反馈类型", "期望结果", "影响范围"):
        assert field in template


def test_p2_todo_nonempty():
    text = (REPO_ROOT / "docs/GOVERNANCE-P2-TODO.md").read_text(encoding="utf-8")
    assert "P2" in text
    assert text.count("| P2-") >= 5


# 6) P0：schema/instances 分离反例
def test_schema_dir_stray_file_fails(tmp_path):
    repo = copy_repo(tmp_path)
    (repo / "schema/stray.json").write_text("{}", encoding="utf-8")
    report = validate_repo(repo)
    assert "schema_dir_layout" in {e["code"] for e in report["errors"]}


# ===================== P2（task-189）：健康度 telemetry / 版本历史 / TAV 边界 =====================

def _write_telemetry(repo: Path, name: str, payload: dict) -> None:
    path = repo / "var" / "telemetry" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_health_metrics_consumption_na_without_telemetry():
    metrics = health_metrics.compute(REPO_ROOT)
    consumption = metrics["dimensions"]["consumption"]
    assert consumption["status"] == "N/A"
    assert "不造" not in consumption.get("reason", "")  # 仅声明原因，不产生假数据
    assert "consumer_count" not in consumption


def test_health_metrics_consumption_with_telemetry(tmp_path):
    repo = copy_repo(tmp_path)
    _write_telemetry(repo, "consumers.json", {"consumers": [
        {"consumer_id": "demo-a", "monthly_calls": 10, "active": True, "satisfaction": 4.5},
        {"consumer_id": "demo-b", "monthly_calls": 30, "active": False},
    ]})
    consumption = health_metrics.compute(repo)["dimensions"]["consumption"]
    assert consumption["status"].startswith("available")
    assert consumption["consumer_count"] == 2
    assert consumption["monthly_calls"] == 40
    assert consumption["active_ratio"] == 0.5
    assert consumption["satisfaction_avg"] == 4.5


def test_health_metrics_ecosystem_with_telemetry(tmp_path):
    repo = copy_repo(tmp_path)
    _write_telemetry(repo, "ecosystem.json", {"contributors": [{"id": "c1"}, {"id": "c2"}],
                                              "external_feedback": {"opened": 3, "closed": 2, "adopted": 1}})
    ecosystem = health_metrics.compute(repo)["dimensions"]["ecosystem"]
    assert ecosystem["status"].startswith("available")
    assert ecosystem["contributor_count"] == 2
    assert ecosystem["external_feedback"] == {"opened": 3, "closed": 2, "adopted": 1}


def test_health_metrics_invalid_telemetry_stays_na(tmp_path):
    repo = copy_repo(tmp_path)
    path = repo / "var" / "telemetry" / "consumers.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{not-json", encoding="utf-8")
    consumption = health_metrics.compute(repo)["dimensions"]["consumption"]
    assert consumption["status"] == "N/A"
    assert "解析失败" in consumption["reason"]


def test_health_metrics_stale_version_refs(tmp_path):
    repo = copy_repo(tmp_path)
    patch_json(repo / "instances/laws/law_wacc.json",
               lambda p: p["ontology_ref"].update(version="9.9.9"))
    semantic = health_metrics.compute(repo)["dimensions"]["semantic"]
    assert semantic["stale_version_ref_count"] >= 1
    assert semantic["stale_version_ref_ratio"] > 0


# 健康度必须按 registry 当前版本计算，不能绑定 versions[0]（历史最早的一版）
def test_health_metrics_uses_current_version_not_first(tmp_path):
    repo = copy_repo(tmp_path)

    def add_history(p):
        current = p["versions"][0]
        old = dict(current)
        old.update({"ontology_version": "onto-2025.01", "date": "2025-01-01",
                    "schemas": {k: "0.9.0" for k in
                                ("domain_law", "knowledge_point", "report", "corpus")}})
        p["versions"] = [old, current]          # 历史版本排在当前版本之前

    patch_json(repo / "schema/registry.json", add_history)
    semantic = health_metrics.compute(repo)["dimensions"]["semantic"]
    # 全部实例都指向当前版本 -> 不该有任何 stale
    assert semantic["stale_version_ref_count"] == 0
    assert semantic["stale_version_ref_ratio"] == 0.0
    assert semantic["version_ref_consistency"] == 1.0
    # 与校验器结论一致
    assert validate_repo(repo)["ok"] is True

    # 只有真正钉在旧版本的实例才算 stale
    patch_json(repo / "instances/laws/law_wacc.json",
               lambda p: p["ontology_ref"].update(version="0.9.0"))
    semantic = health_metrics.compute(repo)["dimensions"]["semantic"]
    assert semantic["stale_version_ref_count"] == 1
    assert semantic["version_ref_consistency"] < 1.0
    codes = {e["code"] for e in validate_repo(repo)["errors"]}
    assert "ontology_ref_version_mismatch" in codes


def test_validator_detects_version_not_in_registry_history(tmp_path):
    repo = copy_repo(tmp_path)
    patch_json(repo / "instances/knowledge_points/kp_wacc.json",
               lambda p: p["ontology_ref"].update(version="9.9.9"))
    codes = {e["code"] for e in validate_repo(repo)["errors"]}
    assert "ontology_ref_version_missing" in codes


def test_validator_accepts_historical_registered_version(tmp_path):
    repo = copy_repo(tmp_path)
    patch_json(repo / "schema/registry.json", lambda p: p["versions"].append({
        "ontology_version": "onto-2025.01", "date": "2025-01-01",
        "schemas": {"domain_law": "0.9.0", "knowledge_point": "0.9.0",
                    "report": "0.9.0", "corpus": "0.9.0"}}))
    patch_json(repo / "instances/laws/law_wacc.json",
               lambda p: p["ontology_ref"].update(version="0.9.0"))
    codes = {e["code"] for e in validate_repo(repo)["errors"]}
    assert "ontology_ref_version_missing" not in codes  # 0.9.0 在版本历史中
    assert "ontology_ref_version_mismatch" in codes     # 但不是当前版本 → 仍提示不匹配


def test_tav_scope_note_exists_and_boundaries():
    path = REPO_ROOT / "docs/TAV-SCOPE-NOTE.md"
    assert path.is_file()
    text = path.read_text(encoding="utf-8")
    for keyword in ("TAV", "身份", "能力", "价值", "≠", "不宣称符合"):
        assert keyword in text
    assert "GB/Z 185" in text and "GB/T 47475" in text


def test_readme_and_changelog_updated():
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    changelog = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "TAV-SCOPE-NOTE" in readme
    assert "telemetry" in readme or "消费" in readme
    assert "P2" in changelog and "TAV" in changelog
