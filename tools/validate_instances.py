#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ontology-lab 实例校验器（T-box/A-box 分离实验；离线、0 API、无第三方依赖）。

校验内容：
1. T-box：schema/ 四个 JSON Schema（domain_law/knowledge_point/report/corpus）+ registry.json + registry.schema.json；
   - 每个 schema 有 $schema/$id/x-schema-version；版本必须已在 registry 注册；
   - registry 的 ontology_version 必须存在于 versions；
2. A-box：instances/ 下各类实例：
   - 按目录选择对应 schema 做 JSON Schema 子集校验（内置离线校验器，支持
     type/required/properties/additionalProperties/items/enum/const/pattern/minLength/minItems/
     oneOf/anyOf/allOf/$ref/$defs）；
   - ontology_version 存在于 registry；namespace 已注册；law_id/知识点 id 命名空间合法前缀；
   - 报告/知识点引用 id 必须存在（悬空引用检测）；全局 id 唯一；
3. 反例检测（fail-closed，退出非零）：
   - 实例中混入 schema 结构关键字（把"实例当 schema"）→ instance_looks_like_schema；
   - schema/ 目录混入实例文件、instances/ 目录混入 .schema.json → 明确报错；
   - schema 把具体法则值写进定义（properties.*.const 等）→ schema_encodes_instance_value；
   - 缺版本字段/版本未注册/命名空间冲突/悬空引用 → 对应错误码。

用法：
    python tools/validate_instances.py                 # 校验仓库根，打印摘要；exit 0/1
    python tools/validate_instances.py --json          # JSON 输出
    python tools/validate_instances.py --report out.json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_DIR = "schema"
INSTANCE_DIR = "instances"
REGISTRY_NAME = "registry.json"
SUBDIR_SCHEMA = {
    "laws": "domain_law",
    "knowledge_points": "knowledge_point",
    "reports": "report",
    "corpus": "corpus",
}
SCHEMA_FILES = ("domain_law.schema.json", "knowledge_point.schema.json", "report.schema.json", "corpus.schema.json")
REPORT_MIN_FIELDS = ("schema_version", "report_id", "ai_generated", "verdict", "disclaimer", "review_queue")
SCHEMA_KEYWORDS = ("$schema", "$id", "$ref", "$defs", "definitions", "properties",
                   "additionalProperties", "patternProperties", "allOf", "anyOf", "oneOf", "not")
ALLOWED_CONST_FIELDS = {"schema_version", "ontology_version", "report_type"}
ID_PATTERNS = {
    "laws": re.compile(r"^[a-z0-9]+(\.[a-z0-9_]+)+$"),
    "knowledge_points": re.compile(r"^[a-z0-9]+(\.[a-z0-9_]+)+$"),
    "corpus": re.compile(r"^corpus\.[a-z0-9_]+(\.[a-z0-9_]+)+$"),
    "reports": re.compile(r"^sha256:[0-9a-f]{16,64}$"),
}


class LintError(dict):
    def __init__(self, code: str, path: str, message: str):
        super().__init__(code=code, path=path, message=message)


def _err(errors: list, code: str, path: str, message: str) -> None:
    errors.append(LintError(code, path, message))


def load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {"__load_error__": str(exc)}


# ---------------------------------------------------------------------------
# 内置 JSON Schema 子集校验器（离线；无第三方依赖）
# ---------------------------------------------------------------------------
def _type_ok(value, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return (isinstance(value, (int, float)) and not isinstance(value, bool))
    if expected == "null":
        return value is None
    return True


def _resolve_ref(root: dict, ref: str):
    if not ref.startswith("#/"):
        return None
    node = root
    for part in ref[2:].split("/"):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def validate_jsonschema(value, schema, path: str = "$", root=None) -> list[dict]:
    """JSON Schema draft 2020-12 子集校验；返回 [{code,path,message}]。"""
    errors: list[dict] = []
    if root is None:
        root = schema
    if not isinstance(schema, dict):
        return errors
    if "$ref" in schema:
        target = _resolve_ref(root, str(schema["$ref"]))
        if target is None:
            _err(errors, "schema", path, f"无法解析 $ref：{schema['$ref']}")
        else:
            errors.extend(validate_jsonschema(value, target, path, root))
        return errors
    expected_type = schema.get("type")
    if expected_type is not None:
        types = expected_type if isinstance(expected_type, list) else [expected_type]
        if not any(_type_ok(value, item) for item in types):
            _err(errors, "schema", path, f"类型应为 {expected_type}，实际 {type(value).__name__}")
            return errors
    if "const" in schema and value != schema["const"]:
        _err(errors, "schema", path, f"应等于常量 {schema['const']!r}")
    if "enum" in schema and value not in schema["enum"]:
        _err(errors, "schema", path, f"应为枚举之一 {schema['enum']!r}")
    if isinstance(value, str):
        if "minLength" in schema and len(value) < int(schema["minLength"]):
            _err(errors, "schema", path, f"长度应 ≥{schema['minLength']}")
        if "maxLength" in schema and len(value) > int(schema["maxLength"]):
            _err(errors, "schema", path, f"长度应 ≤{schema['maxLength']}")
        if "pattern" in schema and not re.search(str(schema["pattern"]), value):
            _err(errors, "schema", path, f"不匹配模式 {schema['pattern']}")
    if isinstance(value, list):
        if "minItems" in schema and len(value) < int(schema["minItems"]):
            _err(errors, "schema", path, f"元素数应 ≥{schema['minItems']}")
        if "maxItems" in schema and len(value) > int(schema["maxItems"]):
            _err(errors, "schema", path, f"元素数应 ≤{schema['maxItems']}")
        if isinstance(schema.get("items"), dict):
            for index, item in enumerate(value):
                errors.extend(validate_jsonschema(item, schema["items"], f"{path}[{index}]", root))
    if isinstance(value, dict):
        for field in schema.get("required") or []:
            if field not in value:
                _err(errors, "schema", path, f"缺少必填字段 {field}")
        properties = schema.get("properties") or {}
        additional = schema.get("additionalProperties", True)
        for key, item in value.items():
            if key in properties:
                errors.extend(validate_jsonschema(item, properties[key], f"{path}.{key}", root))
            elif additional is False:
                _err(errors, "schema", path, f"不允许的额外字段 {key}")
            elif isinstance(additional, dict):
                errors.extend(validate_jsonschema(item, additional, f"{path}.{key}", root))
    for keyword in ("allOf", "anyOf", "oneOf"):
        branches = schema.get(keyword)
        if not branches:
            continue
        branch_results = [validate_jsonschema(value, branch, path, root) for branch in branches]
        if keyword == "allOf":
            for result in branch_results:
                errors.extend(result)
        elif keyword == "anyOf":
            if all(result for result in branch_results):
                _err(errors, "schema", path, "anyOf 无匹配分支")
        elif keyword == "oneOf":
            if sum(1 for result in branch_results if not result) != 1:
                _err(errors, "schema", path, "oneOf 需恰好一个分支匹配")
    return errors


# ---------------------------------------------------------------------------
# 仓库级校验
# ---------------------------------------------------------------------------
def _scan_schema_keywords(value, path="$") -> list[tuple[str, str]]:
    hits = []
    if isinstance(value, dict):
        for key, item in value.items():
            if key in SCHEMA_KEYWORDS:
                hits.append((path, key))
            hits.extend(_scan_schema_keywords(item, f"{path}.{key}"))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            hits.extend(_scan_schema_keywords(item, f"{path}[{index}]"))
    return hits


def _schema_encodes_instance_value(schema: dict) -> list[tuple[str, str]]:
    """检测 schema 中是否把具体实例值写死（如 properties.law_id.const）。"""
    hits = []
    for name, definition in (schema.get("properties") or {}).items():
        if not isinstance(definition, dict):
            continue
        if "const" in definition and name not in ALLOWED_CONST_FIELDS:
            if not isinstance(definition["const"], bool):  # 布尔开关（如 synthetic=true）属结构约束，非实例值
                hits.append((name, repr(definition["const"])[:60]))
        if isinstance(definition.get("enum"), list) and name not in ALLOWED_CONST_FIELDS:
            if any(isinstance(v, str) and re.match(r"^[a-z0-9]+(\.[a-z0-9_]+)+$", v) for v in definition["enum"]):
                hits.append((name, "enum 含具体实例 id"))
    for top in ("examples", "example", "default", "instance_values", "law_instance"):
        if top in schema:
            hits.append((top, "schema 中出现实例值字段"))
    return hits


def validate_repo(root: Path = ROOT) -> dict:
    root = Path(root)
    errors: list[dict] = []
    checks = [
        "registry_loaded", "schemas_registered", "schema_meta", "instance_schema_validation",
        "version_registered", "namespace_registered", "namespace_prefix", "id_unique",
        "references_resolved", "schema_in_instances", "instance_looks_like_schema",
        "schema_encodes_instance_value", "unexpected_file", "registry_schema_valid",
        "schema_dir_layout", "instance_ontology_ref", "ontology_ref_version_registered",
    ]
    registry_path = root / SCHEMA_DIR / REGISTRY_NAME
    registry = load_json(registry_path) if registry_path.is_file() else None
    if not isinstance(registry, dict) or "__load_error__" in (registry or {}):
        _err(errors, "registry_missing", str(registry_path), "缺少或无法解析 registry.json")
        registry = {}
    current_version = registry.get("ontology_version")
    versions = registry.get("versions") or []
    version_map = {entry.get("ontology_version"): entry for entry in versions if isinstance(entry, dict)}
    if not current_version or current_version not in version_map:
        _err(errors, "registry_structure", str(registry_path), "registry.ontology_version 未在 versions 中登记")
    namespaces = set(registry.get("namespaces") or [])
    # 全量历史版本（用于检查 ontology_ref.version 是否"存在于 registry"，而不只是当前版本）
    registered_version_history: dict[str, set[str]] = {}
    for entry in versions:
        for schema_id, version in ((entry or {}).get("schemas") or {}).items():
            registered_version_history.setdefault(schema_id, set()).add(version)

    # --- T-box schemas ---
    schemas: dict[str, dict] = {}
    for filename in SCHEMA_FILES:
        path = root / SCHEMA_DIR / filename
        name = filename.split(".")[0]
        if not path.is_file():
            _err(errors, "schema_missing", str(path), f"缺少 schema 文件 {filename}")
            continue
        schema = load_json(path)
        if not isinstance(schema, dict) or "__load_error__" in schema:
            _err(errors, "schema_missing", str(path), f"schema 无法解析：{filename}")
            continue
        schemas[name] = schema
        if "$schema" not in schema or "$id" not in schema:
            _err(errors, "schema_meta_missing", str(path), "$schema/$id 缺失")
        schema_version = schema.get("x-schema-version")
        registered = ((version_map.get(current_version) or {}).get("schemas") or {}).get(name)
        if registered is None:
            _err(errors, "schema_version_unregistered", str(path), f"schema {name} 未在 registry 当前版本注册")
        elif schema_version != registered:
            _err(errors, "schema_version_unregistered", str(path),
                 f"schema {name} 版本 {schema_version!r} ≠ 注册版本 {registered!r}")
        for prop, value in _schema_encodes_instance_value(schema):
            _err(errors, "schema_encodes_instance_value", f"{path}:properties.{prop}",
                 f"schema 写入了具体实例值 {value}（应只定义结构）")
    for name in ((version_map.get(current_version) or {}).get("schemas") or {}):
        if name not in schemas:
            _err(errors, "schema_missing", str(root / SCHEMA_DIR), f"registry 注册了 {name} 但缺少 schema 文件")
    # --- registry schema（P0：registry 结构强制）---
    registry_schema_path = root / SCHEMA_DIR / "registry.schema.json"
    if not registry_schema_path.is_file():
        _err(errors, "registry_schema_missing", str(registry_schema_path), "缺少 registry.schema.json")
    else:
        registry_schema = load_json(registry_schema_path)
        if not isinstance(registry_schema, dict) or "__load_error__" in registry_schema:
            _err(errors, "registry_schema", str(registry_schema_path), "registry.schema.json 无法解析")
        else:
            for issue in validate_jsonschema(registry, registry_schema, path=str(registry_path),
                                             root=registry_schema):
                _err(errors, "registry_schema", f"{registry_path}:{issue['path']}", issue["message"])

    # --- schema 目录布局（P0：schema 与实例分离）---
    allowed_schema_files = set(SCHEMA_FILES) | {REGISTRY_NAME, "registry.schema.json"}
    if (root / SCHEMA_DIR).is_dir():
        for path in sorted((root / SCHEMA_DIR).iterdir()):
            if path.is_file() and path.name not in allowed_schema_files and path.suffix == ".json":
                _err(errors, "schema_dir_layout", str(path), f"schema/ 出现未登记文件 {path.name}")
            elif path.is_dir():
                _err(errors, "schema_dir_layout", str(path), "schema/ 不应包含子目录")

    report_schema = schemas.get("report") or {}
    for field in REPORT_MIN_FIELDS:
        if field not in (report_schema.get("properties") or {}):
            _err(errors, "report_schema_minimal", str(root / SCHEMA_DIR / "report.schema.json"),
                 f"report schema 缺 REPORT-SPEC 最小字段 {field}")

    # --- A-box instances ---
    instance_root = root / INSTANCE_DIR
    ids: dict[str, str] = {}
    laws: dict[str, dict] = {}
    kps: dict[str, dict] = {}
    corpus: dict[str, dict] = {}
    reports: list[dict] = []
    counts = {"laws": 0, "knowledge_points": 0, "corpus": 0, "reports": 0}
    if not instance_root.is_dir():
        _err(errors, "registry_missing", str(instance_root), "缺少 instances/ 目录")
    else:
        for path in sorted(instance_root.rglob("*")):
            if not path.is_file():
                continue
            relative = path.relative_to(instance_root)
            parts = relative.parts
            directory = parts[0] if parts else ""
            if directory not in SUBDIR_SCHEMA:
                _err(errors, "unexpected_file", str(path), f"instances/ 下未知目录 {directory}")
                continue
            if path.suffix != ".json":
                _err(errors, "unexpected_file", str(path), f"实例目录只允许 .json：{relative}")
                continue
            if path.name.endswith(".schema.json"):
                _err(errors, "schema_in_instances", str(path), "实例目录混入 schema 文件")
                continue
            payload = load_json(path)
            if not isinstance(payload, dict) or "__load_error__" in payload:
                _err(errors, "invalid_json", str(path), "实例 JSON 无法解析")
                continue
            for keyword_path, keyword in _scan_schema_keywords(payload):
                _err(errors, "instance_looks_like_schema", f"{path}:{keyword_path}",
                     f"实例含 schema 结构关键字 {keyword}（实例当 schema）")

            schema_name = SUBDIR_SCHEMA[directory]
            # P0：实例必须带 ontology_ref{id,version}，且与 registry 注册一致
            ontology_ref = payload.get("ontology_ref")
            if not isinstance(ontology_ref, dict) or not ontology_ref.get("id") or not ontology_ref.get("version"):
                _err(errors, "ontology_ref_missing", str(path), "实例缺少 ontology_ref{id,version}")
            else:
                registered_versions = (version_map.get(current_version) or {}).get("schemas") or {}
                ref_id = ontology_ref.get("id")
                ref_version = ontology_ref.get("version")
                if ref_id not in registered_versions:
                    _err(errors, "ontology_ref_unknown", str(path), f"ontology_ref.id {ref_id!r} 未在 registry 注册")
                elif ref_version not in registered_version_history.get(ref_id, set()):
                    _err(errors, "ontology_ref_version_missing", str(path),
                         f"ontology_ref.version {ref_version!r} 不在 registry 的 {ref_id} 版本历史中")
                if ref_id in registered_versions and ref_version != registered_versions.get(ref_id):
                    _err(errors, "ontology_ref_version_mismatch", str(path),
                         f"ontology_ref.version {ref_version!r} ≠ registry {ref_id} {registered_versions.get(ref_id)!r}")
                elif schema_name != "(inline)" and ref_id != schema_name:
                    _err(errors, "ontology_ref_schema_mismatch", str(path),
                         f"ontology_ref.id {ref_id!r} ≠ 目录对应 schema {schema_name!r}")

            if schema_name == "(inline)":
                # 语料元数据：轻量内联结构（实验简化；只有 id/来源/license/难度，无题干）
                for field in ("id", "namespace", "ontology_version", "source_status", "license", "difficulty", "synthetic"):
                    if field not in payload:
                        _err(errors, "schema", str(path), f"语料元数据缺少 {field}")
                if payload.get("difficulty") not in ("易", "中", "难"):
                    _err(errors, "schema", str(path), "语料 difficulty 应为 易/中/难")
                if any(key in payload for key in ("problem", "stem", "text", "content")):
                    _err(errors, "schema", str(path), "语料元数据不得含题干/正文")
            else:
                schema = schemas.get(schema_name)
                if schema is None:
                    _err(errors, "schema_missing", str(path), f"缺少 {schema_name} schema，无法校验")
                else:
                    for issue in validate_jsonschema(payload, schema, path=str(relative), root=schema):
                        _err(errors, "schema", f"{path}:{issue['path']}", issue["message"])

            if payload.get("ontology_version") not in version_map:
                _err(errors, "version_unknown", str(path),
                     f"ontology_version {payload.get('ontology_version')!r} 未在 registry 注册")
            namespace = payload.get("namespace")
            if directory != "reports" and namespace not in namespaces:
                _err(errors, "namespace_unregistered", str(path), f"namespace {namespace!r} 未在 registry 注册")
            if directory == "laws":
                law_id = payload.get("law_id")
                if not law_id or not ID_PATTERNS["laws"].fullmatch(str(law_id)):
                    _err(errors, "namespace_mismatch", str(path), f"law_id 非法：{law_id!r}")
                elif not str(law_id).startswith(f"{namespace}."):
                    _err(errors, "namespace_mismatch", str(path), f"law_id {law_id} 不以 namespace {namespace} 为前缀")
                laws[str(law_id)] = payload
                count_id = str(law_id)
            elif directory == "knowledge_points":
                kp_id = payload.get("id")
                if not kp_id or not ID_PATTERNS["knowledge_points"].fullmatch(str(kp_id)):
                    _err(errors, "namespace_mismatch", str(path), f"知识点 id 非法：{kp_id!r}")
                elif not str(kp_id).startswith(f"{namespace}."):
                    _err(errors, "namespace_mismatch", str(path), f"知识点 id {kp_id} 不以 namespace {namespace} 为前缀")
                kps[str(kp_id)] = payload
                count_id = str(kp_id)
            elif directory == "corpus":
                corpus_id = payload.get("id")
                if not corpus_id or not ID_PATTERNS["corpus"].fullmatch(str(corpus_id)):
                    _err(errors, "namespace_mismatch", str(path), f"语料 id 非法：{corpus_id!r}")
                corpus[str(corpus_id)] = payload
                count_id = str(corpus_id)
            else:  # reports
                report_id = payload.get("report_id")
                reports.append(payload)
                count_id = f"{path.name}:{report_id}"
            counts[directory] = counts.get(directory, 0) + 1
            if count_id in ids:
                _err(errors, "duplicate_id", str(path), f"重复 id：{count_id}（已出现在 {ids[count_id]}）")
            else:
                ids[count_id] = str(path)

    # --- 引用解析（悬空引用检测）---
    for kp_id, kp in kps.items():
        for prerequisite in kp.get("prerequisites") or []:
            if prerequisite not in kps:
                _err(errors, "dangling_ref", f"instances/knowledge_points/{kp_id}",
                     f"prerequisites 引用不存在：{prerequisite}")
            elif not str(prerequisite).startswith(str(kp.get("namespace")) + "."):
                _err(errors, "namespace_mismatch", f"instances/knowledge_points/{kp_id}",
                     f"prerequisites 跨命名空间未声明：{prerequisite}")
        for law_id in kp.get("laws") or []:
            if law_id not in laws:
                _err(errors, "dangling_ref", f"instances/knowledge_points/{kp_id}",
                     f"laws 引用不存在：{law_id}")
    for report in reports:
        references = report.get("references") or {}
        for law_id in references.get("laws") or []:
            if law_id not in laws:
                _err(errors, "dangling_ref", "instances/reports",
                     f"报告 laws 引用不存在：{law_id}")
        for kp_id in references.get("knowledge_points") or []:
            if kp_id not in kps:
                _err(errors, "dangling_ref", "instances/reports",
                     f"报告 knowledge_points 引用不存在：{kp_id}")
        for corpus_id in references.get("corpus") or []:
            if corpus_id not in corpus:
                _err(errors, "dangling_ref", "instances/reports",
                     f"报告 corpus 引用不存在：{corpus_id}")

    return {
        "ok": not errors,
        "root": str(root),
        "ontology_version": current_version,
        "counts": {"schemas": len(schemas), **counts,
                   "instances_total": sum(counts.values())},
        "checks": checks,
        "errors": errors,
        "error_codes": sorted({error["code"] for error in errors}),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ontology-lab 实例校验（T-box/A-box；离线 0 API）")
    parser.add_argument("--root", default=str(ROOT), help="仓库根（默认本仓）")
    parser.add_argument("--json", action="store_true", help="JSON 输出")
    parser.add_argument("--report", default=None, help="写出 JSON 报告路径")
    args = parser.parse_args(argv)
    report = validate_repo(Path(args.root))
    if args.report:
        Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n",
                                     encoding="utf-8")
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        counts = report["counts"]
        print(f"ontology-lab 校验：{'PASS' if report['ok'] else 'FAIL'}（ontology {report['ontology_version']}）")
        print(f"  计数：schemas={counts['schemas']} laws={counts['laws']} "
              f"knowledge_points={counts['knowledge_points']} corpus={counts['corpus']} "
              f"reports={counts['reports']} total={counts['instances_total']}")
        print(f"  检查项：{len(report['checks'])} 类；错误 {len(report['errors'])} 条")
        for error in report["errors"][:30]:
            print(f"  - [{error['code']}] {error['path']}: {error['message']}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
