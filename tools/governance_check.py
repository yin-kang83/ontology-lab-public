#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ontology-lab 治理检查清单脚本（P1：启动/构建/运营 checklist 的机器可校验部分；离线 0 API）。

把 `docs/GOVERNANCE-CHECKLIST.md` 中可自动检查的项落成脚本：
- 启动/构建/运营所需的治理文档/模板存在且含必需小节；
- 校验器、发布检查、健康度指标可运行且通过（实验仓基线）；
- P2 TODO 清单存在且非空；CHANGELOG 含当前版本。

人工项（业务方确认、专家评审、满意度调查等）不在本脚本内，仍由 checklist 文档逐项签核。
用法：python tools/governance_check.py [--root PATH] [--json]；exit 0 PASS / 1 FAIL。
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

from release_check import run as release_run  # noqa: E402
from health_metrics import compute as health_compute  # noqa: E402
from validate_instances import REGISTRY_NAME, SCHEMA_DIR, load_json, validate_repo  # noqa: E402

DOCS = {
    "GOVERNANCE-CHECKLIST.md": ("启动", "构建", "运营"),
    "RFC-PROCESS.md": ("提案", "影响分析", "评审", "灰度", "发布"),
    "CONSUMER-FEEDBACK.md": ("反馈", "闭环", "SLA"),
    "GOVERNANCE-P2-TODO.md": ("P2",),
}
TEMPLATES = {
    "rfc/TEMPLATE.md": ("标题", "变更类型", "影响分析", "评审", "发布", "回滚"),
    "feedback/ISSUE-TEMPLATE.md": ("反馈类型", "期望结果", "影响范围"),
}


def run(root: Path = ROOT) -> dict:
    root = Path(root)
    checks: list[dict] = []
    errors: list[str] = []

    def check(check_id: str, ok: bool, detail: str) -> None:
        checks.append({"id": check_id, "status": "PASS" if ok else "FAIL", "detail": detail})
        if not ok:
            errors.append(f"{check_id}: {detail}")

    # 1) 校验器基线
    report = validate_repo(root)
    check("G1_validator", report["ok"], f"实例校验 {'PASS' if report['ok'] else 'FAIL'}（错误 {len(report['errors'])}）")
    # 2) 发布检查
    release = release_run(root)
    check("G2_release_check", release["ok"], f"发布检查 {'PASS' if release['ok'] else 'FAIL'}（失败 {len(release['errors'])}）")
    # 3) 健康度指标可计算
    health = health_compute(root)
    check("G3_health_metrics", health["status"] in ("OK", "WARN"),
          f"健康度 {health['status']}；消费/生态={health['dimensions']['consumption']['status']}")
    # 4) 治理文档存在且含必需小节
    for rel, sections in DOCS.items():
        path = root / "docs" / rel
        exists = path.is_file()
        missing = []
        if exists:
            text = path.read_text(encoding="utf-8")
            missing = [section for section in sections if section not in text]
        check(f"G4_doc_{rel.replace('/', '_')}", exists and not missing,
              f"{rel} {'存在' if exists else '缺失'}" + (f"，缺小节 {missing}" if missing else ""))
    # 5) 模板存在且含必需字段
    for rel, fields in TEMPLATES.items():
        path = root / "docs" / rel
        exists = path.is_file()
        missing = []
        if exists:
            text = path.read_text(encoding="utf-8")
            missing = [field for field in fields if field not in text]
        check(f"G5_template_{rel.replace('/', '_')}", exists and not missing,
              f"{rel} {'存在' if exists else '缺失'}" + (f"，缺字段 {missing}" if missing else ""))
    # 6) P2 TODO 非空
    p2_path = root / "docs" / "GOVERNANCE-P2-TODO.md"
    p2_ok = p2_path.is_file() and len(p2_path.read_text(encoding="utf-8").strip()) > 200
    check("G6_p2_todo", p2_ok, "GOVERNANCE-P2-TODO.md 存在且非空" if p2_ok else "P2 TODO 缺失/过短")
    # 7) CHANGELOG
    registry = load_json(root / SCHEMA_DIR / REGISTRY_NAME)
    current = registry.get("ontology_version") if isinstance(registry, dict) else None
    changelog = root / "CHANGELOG.md"
    changelog_ok = changelog.is_file() and bool(current) and str(current) in changelog.read_text(encoding="utf-8")
    check("G7_changelog", changelog_ok, f"CHANGELOG {'含' if changelog_ok else '未含'} {current!r}")
    # 8) schema/实例分离（目录级）
    separation_ok = (root / "schema").is_dir() and (root / "instances").is_dir()
    stray = [p.name for p in (root / "schema").glob("*.json") if p.name.endswith(".schema.json") is False
             and p.name not in (REGISTRY_NAME, "registry.schema.json")] if separation_ok else []
    check("G8_separation", separation_ok and not stray,
          "schema/instances 分离" + (f"，schema 未登记文件 {stray}" if stray else ""))

    return {"ok": not errors, "root": str(root), "ontology_version": current,
            "checks": checks, "errors": errors,
            "note": "人工项（业务方确认/专家评审/满意度）不由脚本代替，按 docs/GOVERNANCE-CHECKLIST.md 签核。"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ontology-lab 治理检查清单（可自动项；离线）")
    parser.add_argument("--root", default=str(ROOT))
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--report", default=None)
    args = parser.parse_args(argv)
    result = run(Path(args.root))
    if args.report:
        Path(args.report).write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"治理检查：{'PASS' if result['ok'] else 'FAIL'}（ontology {result.get('ontology_version')}）")
        for item in result["checks"]:
            print(f"  [{item['status']}] {item['id']}: {item['detail']}")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
