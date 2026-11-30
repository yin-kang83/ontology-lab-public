#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ontology-lab 发布/版本检查（治理 P0/P1：SemVer + registry 强制 + 发布前清单；离线 0 API）。

检查项：
R1 registry 可解析且通过 registry.schema.json
R2 registry / schema 版本为合法 SemVer；ontology_version 在 versions 中登记
R3 schema 文件齐全，x-schema-version 与 registry 当前版本一致
R4 实例均带 ontology_ref{id,version} 且解析到 registry 注册版本
R5 实例 ontology_version == registry 当前版本
R6 知识库校验器全绿（validate_repo）
R7 CHANGELOG 含当前 ontology_version 与最新发布记录
R8 schema/ 与 instances/ 目录分离（schema/ 无未登记文件；instances/ 无 .schema.json）

用法：python tools/release_check.py [--root PATH] [--json]；exit 0 PASS / 1 FAIL。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from validate_instances import (  # noqa: E402
    SCHEMA_DIR, SCHEMA_FILES, INSTANCE_DIR, REGISTRY_NAME, load_json,
    validate_jsonschema, validate_repo,
)

SEMVER_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")
ONTO_VERSION_RE = re.compile(r"^onto-[0-9]{4}\.[0-9]{2}(\.[0-9]+)?$")
CHANGELOG_NAME = "CHANGELOG.md"


def _check(checks: list[dict], check_id: str, ok: bool, detail: str) -> bool:
    checks.append({"id": check_id, "status": "PASS" if ok else "FAIL", "detail": detail})
    return ok


def run(root: Path = ROOT) -> dict:
    root = Path(root)
    checks: list[dict] = []
    errors: list[str] = []
    registry_path = root / SCHEMA_DIR / REGISTRY_NAME
    registry = load_json(registry_path) if registry_path.is_file() else None

    # R1 registry 结构
    registry_ok = isinstance(registry, dict) and "__load_error__" not in (registry or {})
    _check(checks, "R1_registry_loaded", registry_ok,
           "registry.json 可解析" if registry_ok else f"缺少/无法解析 {registry_path}")
    if not registry_ok:
        return {"ok": False, "root": str(root), "checks": checks,
                "errors": ["registry.json 无法解析，后续检查跳过"]}
    schema_path = root / SCHEMA_DIR / "registry.schema.json"
    schema_ok = schema_path.is_file()
    if schema_ok:
        registry_schema = load_json(schema_path)
        issues = validate_jsonschema(registry, registry_schema, root=registry_schema) \
            if "__load_error__" not in (registry_schema or {}) else [{"message": "registry.schema.json 无法解析"}]
        _check(checks, "R2_registry_schema", not issues,
               "registry 符合 registry.schema.json" if not issues else f"{len(issues)} 个结构问题")
        errors.extend(f"registry_schema: {issue.get('message')}" for issue in issues)
    else:
        _check(checks, "R2_registry_schema", False, "缺少 schema/registry.schema.json")
        errors.append("缺少 schema/registry.schema.json")

    current = registry.get("ontology_version")
    versions = registry.get("versions") or []
    version_map = {entry.get("ontology_version"): entry for entry in versions if isinstance(entry, dict)}
    semver_ok = bool(isinstance(current, str) and ONTO_VERSION_RE.match(current) and current in version_map)
    _check(checks, "R3_ontology_version", semver_ok,
           f"ontology_version={current!r}，versions={len(versions)} 条")
    if not semver_ok:
        errors.append(f"ontology_version {current!r} 非法或未在 versions 登记")
    registered_schemas = (version_map.get(current) or {}).get("schemas") or {}
    schema_semver_ok = all(isinstance(v, str) and SEMVER_RE.match(v) for v in registered_schemas.values()) \
        and bool(registered_schemas)
    _check(checks, "R4_schema_semver", schema_semver_ok,
           f"registered schemas={registered_schemas}")
    if not schema_semver_ok:
        errors.append("registry schema 版本不是合法 SemVer 或为空")

    # R5 schema 文件与版本登记一致
    schema_files_ok = True
    for filename in SCHEMA_FILES:
        path = root / SCHEMA_DIR / filename
        name = filename.split(".")[0]
        if not path.is_file():
            schema_files_ok = False
            errors.append(f"缺少 schema 文件：{filename}")
            continue
        payload = load_json(path)
        version = payload.get("x-schema-version") if isinstance(payload, dict) else None
        if version != registered_schemas.get(name):
            schema_files_ok = False
            errors.append(f"{filename} 版本 {version!r} ≠ 注册 {registered_schemas.get(name)!r}")
    _check(checks, "R5_schema_files", schema_files_ok, f"{len(SCHEMA_FILES)} 个 schema 文件版本与 registry 一致")

    # R6 实例 ontology_ref / ontology_version
    ref_ok = True
    ref_missing = 0
    version_bad = 0
    instance_root = root / INSTANCE_DIR
    instance_files = sorted(p for p in instance_root.rglob("*.json")) if instance_root.is_dir() else []
    for path in instance_files:
        payload = load_json(path) if path.is_file() else None
        if not isinstance(payload, dict) or "__load_error__" in payload:
            ref_ok = False
            errors.append(f"实例无法解析：{path.relative_to(root)}")
            continue
        ref = payload.get("ontology_ref")
        if not isinstance(ref, dict) or not ref.get("id") or not ref.get("version"):
            ref_missing += 1
            ref_ok = False
        elif registered_schemas.get(ref["id"]) != ref["version"]:
            ref_ok = False
            errors.append(f"{path.relative_to(root)} ontology_ref {ref} 未解析到注册版本")
        if payload.get("ontology_version") != current:
            version_bad += 1
            ref_ok = False
    _check(checks, "R6_instance_refs", ref_ok,
           f"实例 {len(instance_files)} 个；缺 ontology_ref {ref_missing}、版本不一致 {version_bad}")
    if not ref_ok:
        errors.append(f"实例引用问题：missing={ref_missing}, version_mismatch={version_bad}")

    # R7 校验器全绿
    report = validate_repo(root)
    _check(checks, "R7_validator", report["ok"],
           f"实例校验 {'PASS' if report['ok'] else 'FAIL'}（错误 {len(report['errors'])} 条）")
    if not report["ok"]:
        errors.extend(f"validator: {err['code']} {err['path']}: {err['message']}" for err in report["errors"][:20])

    # R8 CHANGELOG
    changelog_path = root / CHANGELOG_NAME
    changelog_ok = changelog_path.is_file() and bool(current) and str(current) in changelog_path.read_text(encoding="utf-8")
    _check(checks, "R8_changelog", changelog_ok,
           f"{CHANGELOG_NAME} {'含' if changelog_ok else '缺失或未含'}当前版本 {current!r}")
    if not changelog_ok:
        errors.append(f"{CHANGELOG_NAME} 缺失或未记录当前版本 {current!r}")

    # R9 schema/instances 分离
    separation_ok = True
    if schema_ok and (root / SCHEMA_DIR).is_dir():
        allowed = set(SCHEMA_FILES) | {REGISTRY_NAME, "registry.schema.json"}
        for path in sorted((root / SCHEMA_DIR).iterdir()):
            if path.is_file() and path.suffix == ".json" and path.name not in allowed:
                separation_ok = False
                errors.append(f"schema/ 未登记文件：{path.name}")
            elif path.is_dir():
                separation_ok = False
                errors.append("schema/ 不应包含子目录")
    for path in instance_files:
        if path.name.endswith(".schema.json"):
            separation_ok = False
            errors.append(f"instances/ 混入 schema：{path.relative_to(root)}")
    _check(checks, "R9_separation", separation_ok, "schema/ 与 instances/ 目录分离")

    ok = not errors and all(item["status"] == "PASS" for item in checks)
    return {"ok": ok, "root": str(root), "ontology_version": current,
            "checks": checks, "errors": errors}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ontology-lab 发布/版本检查（SemVer + registry 强制；离线）")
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
        print(f"发布检查：{'PASS' if result['ok'] else 'FAIL'}（ontology {result.get('ontology_version')}）")
        for item in result["checks"]:
            print(f"  [{item['status']}] {item['id']}: {item['detail']}")
        for error in result["errors"][:20]:
            print(f"  - {error}")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
