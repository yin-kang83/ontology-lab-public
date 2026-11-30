# -*- coding: utf-8 -*-
"""效果对照实验测试（task-134）：迁移/干净校验/缺陷检出/植入召回/检索对照/基线/结论边界。
全部离线；实验只在临时目录运行（不污染仓库）。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
for candidate in (REPO_ROOT / "tools", REPO_ROOT):
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

import migrate_from_math_gate as M  # noqa: E402
from validate_instances import validate_repo  # noqa: E402


@pytest.fixture(scope="module")
def experiment(tmp_path_factory):
    out_dir = tmp_path_factory.mktemp("ontology-lab-experiment")
    return M.run_experiment(out_dir)


def test_snapshot_counts():
    snapshot = M.load_snapshot()
    assert len(snapshot["six_domain_laws"]) == 16
    assert len(snapshot["tax_laws"]) == 10
    assert len(snapshot["knowledge_points"]) == 498
    assert len(snapshot["corpus_metadata"]) == 20
    assert len(snapshot["retrieval_pairs"]) == 20
    assert len(snapshot["report_spec_fields"]) == 15


def test_clean_migration_validates(experiment):
    assert experiment["clean_validation"]["ok"] is True
    assert experiment["clean_validation"]["errors"] == []
    assert experiment["clean_validation"]["validated_instances"] == 545
    assert experiment["counts"] == {"laws": 26, "knowledge_points": 498, "corpus": 20, "reports": 1}


def test_defect_detection_and_fix(experiment):
    defects = experiment["modeled_defects"]
    assert defects["total"] == 11
    assert defects["detected"] == 11
    assert defects["detected_recall"] == 1.0
    assert sum(defects["by_severity"].values()) == 11
    assert defects["residual_after_fix"] == 0
    assert defects["fixed"] is True


def test_injected_defect_recall(experiment):
    recall = experiment["recall"]
    assert recall["classes"] == 10
    assert recall["injected"] == 20
    assert recall["detected"] == 20
    assert recall["recall"] == 1.0
    for name, stat in recall["by_class"].items():
        assert stat["injected"] == 2, name
        assert stat["detected"] == 2, name


def test_retrieval_improvement(experiment):
    retrieval = experiment["retrieval"]
    assert retrieval["pairs"] == 20
    flat = retrieval["A_flat_keyword"]
    ontology = retrieval["B_ontology_association"]
    for stats in (flat, ontology):
        assert 0.0 <= stats["hit1_rate"] <= 1.0
        assert 0.0 <= stats["hit3_rate"] <= 1.0
    # 本实验数据：本体关联（stage/节点过滤）优于平铺关键词
    assert ontology["hit1_rate"] >= flat["hit1_rate"]
    assert ontology["hit3_rate"] >= flat["hit3_rate"]


def test_baseline_flat_has_no_automatic_detection(experiment):
    baseline = experiment["baseline_flat"]
    assert baseline["detectable_defects"] == 0
    assert baseline["files"] == 4
    assert baseline["counts"]["laws"] == 26
    assert "无 schema" in baseline["note"]


def test_results_file_and_conclusion_boundaries(tmp_path):
    results = M.run_experiment(tmp_path)
    payload = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))
    assert payload["conclusions"]["unchanged"].startswith("数学正确性")
    assert "不宣称标准符合性" in payload["conclusions"]["boundary"]
    assert results["recall"]["recall"] == 1.0


def test_migrated_instances_conform_to_main_schemas(experiment):
    """迁移实例（在实验根）应能通过主仓校验器（复用同一套 T-box 校验逻辑）。"""
    instances = M.build_instances(M.load_snapshot())
    root = M.write_experiment_root(experiment["baseline_flat"]["path"].rsplit("baseline_flat", 1)[0] + "revalidate",
                                   instances)
    report = validate_repo(root)
    assert report["ok"] is True, report["errors"][:3]
