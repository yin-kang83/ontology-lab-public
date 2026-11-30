# EXPERIMENT-REPORT：T-box / A-box 分离最小实验

> 任务：task-133（独立实验仓 ontology-lab）。状态：**实验性、非生产**；**离线 0 API**；
> 全部示例为**自拟合成数据**，不含教材/真题/客户数据。
> 对齐说明：本报告只作方法论名称级借鉴，**不复制任何标准正文，不写"符合/认证"**；效果对照见
> `docs/EFFECT-COMPARISON.md`（task-134）。

## 0. TL;DR

| 项 | 结果 |
|---|---|
| 实验问题 | T-box（本体/schema）与 A-box（实例/知识图谱）分离是否可工程化执行？ |
| T-box | 3 个 JSON Schema（domain_law / knowledge_point / report）+ `registry.json` 版本注册表 |
| A-box | 11 个合成实例：3 法则 / 5 知识点 / 2 语料元数据 / 1 合成报告 |
| 校验器 | `tools/validate_instances.py`：13 类检查 + 内置离线 JSON Schema 子集校验器（无第三方依赖） |
| 正反例 | **17 项测试全过**：正例 1（全仓 PASS）+ 反例 16（版本/命名空间/悬空引用/实例当 schema/schema 写实例值/schema 混放/重复 id/缺字段/未知文件/CLI 退出码等） |
| 结论（分离可行性） | **可行**：schema 只定义结构、实例只放数据、版本注册表 + 校验器可把多类缺陷变成可执行门禁 |
| 结论（效果） | 本仓 task-133 只验证"可执行"；**是否有改进**（缺陷捕获、检索命中）见 task-134 `EFFECT-COMPARISON.md` |
| 边界 | 内置校验器是 JSON Schema **子集**（非完整实现）；未做 OWL/SHACL 推理；合成数据不代表生产分布 |

## 1. 问题

把本体建模（T-box）与实例数据（A-box）混在"平铺 JSON/文档"里，会出现可执行性缺陷：

1. **结构漂移**：不同文件字段不一致，缺字段/多字段/类型错误只能靠人工肉眼看；
2. **版本漂移**：schema 改了但旧实例仍被当成有效；实例声明了不存在的版本也无人发现；
3. **命名空间冲突**：不同领域/来源的 id 混用，引用靠字符串约定；
4. **悬空引用**：报告/知识点引用了不存在的法则或知识点；
5. **实例当 schema / schema 写实例值**：把 schema 文件当数据读、或把具体法则数值写进 schema 定义，
   导致"约束"与"数据"边界破裂（这是本实验重点反例）；
6. **目录混放**：schema 与实例放错目录，校验工具静默放过。

**问题陈述**：用最小 schema + 实例 + 校验器，能否把这些缺陷变成**可执行检查**（命中即失败），
同时保持"约束（T）"与"数据（A）"的清晰边界？

## 2. 方法

### 2.1 T-box（`schema/`）

| 文件 | 作用 | 关键约束 |
|---|---|---|
| `domain_law.schema.json` | 领域法则结构 | `law_id`/`namespace`/`ontology_version`/`formula`/`params`（名/类型/单位/必填）/`evidence_level`（A/B/C/unknown）/`conditions`/`citations`（只元数据）/`synthetic` |
| `knowledge_point.schema.json` | 知识点结构 | `id`/学段/领域/`concept_definition`/`prerequisites`/`laws`/版本 |
| `report.schema.json` | 报告结构（REPORT-SPEC v1 最小子集） | `schema_version`/`report_id`/`ai_generated`（AI 标识）/`verdict`/`disclaimer`/`review_queue`/`references`/`synthetic` |
| `registry.json` | 版本注册表 | `ontology_version`→`versions`（变更说明 + 三个 schema 版本）；`namespaces` 白名单；`status=experimental` |

原则：**T-box 只放结构与约束**——不许写具体法则 id/数值/实例数据（校验器专门检测）。

### 2.2 A-box（`instances/`）

| 目录 | 数量 | 内容 |
|---|---:|---|
| `laws/` | 3 | 合成法则：折旧（直线法）、WACC、分级税率示意（仅合成参数，非真实税制） |
| `knowledge_points/` | 5 | 合成知识点：折旧、WACC、现值、分级税、复利（自拟定义） |
| `corpus/` | 2 | 语料元数据：仅 id/来源/license/难度，**无题干/正文** |
| `reports/` | 1 | 合成报告：AI 标识 + 判定 + 免责 + 复核队列 + 引用（脱敏、无客户数据） |

### 2.3 校验器（`tools/validate_instances.py`，离线）

13 类检查：

1. `registry_loaded`：registry 可解析且当前版本已登记；
2. `schemas_registered`：schema 版本必须在 registry 登记（**变更需注册表**）；
3. `schema_meta`：schema 有 `$schema/$id/x-schema-version`；
4. `instance_schema_validation`：实例按目录对应 schema 做 JSON Schema 校验（内置子集实现）；
5. `version_registered`：实例 `ontology_version` 必须存在；
6. `namespace_registered`：namespace 在 registry 白名单；
7. `namespace_prefix`：法则/知识点 id 必须以 namespace 为前缀；
8. `id_unique`：全局 id 唯一；
9. `references_resolved`：知识点/报告引用 id 必须存在（悬空引用）；
10. `schema_in_instances`：instances 目录混入 `.schema.json` → 失败；
11. `instance_looks_like_schema`：**实例当 schema**（实例递归出现 schema 结构关键字）→ 失败；
12. `schema_encodes_instance_value`：**schema 写具体实例值**（如 `properties.law_id.const=...`）→ 失败；
13. `unexpected_file`：实例目录出现非 JSON/未知目录 → 失败。

设计要点：**fail-closed**（任一错误 exit 1，报告含 code/path/message）；内置校验器支持
`type/required/properties/additionalProperties/items/enum/const/pattern/minLength/minItems/oneOf/anyOf/allOf/$ref/$defs`
子集，不依赖第三方包、完全离线。

## 3. 结果：正反例矩阵（17 项测试全过）

| # | 用例 | 类型 | 期望 | 结果 |
|---|---|---|---|---|
| 1 | 全仓（3 schema + 11 实例）校验 | 正例 | PASS，0 错误 | ✅ PASS |
| 2 | 法则缺 `formula` | 反例：缺必填字段 | `schema` 错误 | ✅ FAIL |
| 3 | 实例 `ontology_version=onto-1999.01` | 反例：版本未注册 | `version_unknown` | ✅ FAIL |
| 4 | 法则 namespace=`demo.unknown` | 反例：命名空间未注册 | `namespace_unregistered` | ✅ FAIL |
| 5 | 法则 `law_id` 与 namespace 前缀不一致 | 反例：命名空间冲突 | `namespace_mismatch` | ✅ FAIL |
| 6 | 报告引用不存在的法则 | 反例：悬空引用 | `dangling_ref` | ✅ FAIL |
| 7 | 知识点 prerequisites 引用不存在 | 反例：悬空引用 | `dangling_ref` | ✅ FAIL |
| 8 | 实例中混入 `$schema` 关键字 | 反例：实例当 schema | `instance_looks_like_schema` | ✅ FAIL |
| 9 | schema 文件复制进 instances 目录 | 反例：T/A 混放 | `schema_in_instances` | ✅ FAIL |
| 10 | schema 的 `properties.law_id.const` 写具体法则 id | 反例：schema 写实例值 | `schema_encodes_instance_value` | ✅ FAIL |
| 11 | schema `x-schema-version` 改 9.9.9 | 反例：版本变更未注册 | `schema_version_unregistered` | ✅ FAIL |
| 12 | 复制知识点文件（同 id） | 反例：重复 id | `duplicate_id` | ✅ FAIL |
| 13 | instances 目录放 `notes.txt` | 反例：未知文件 | `unexpected_file` | ✅ FAIL |
| 14 | 报告缺 `ai_generated`（AI 标识） | 反例：REPORT-SPEC 最小字段缺失 | `schema` 错误 | ✅ FAIL |
| 15 | registry 当前版本改为未登记版本 | 反例：注册表结构非法 | `registry_structure` | ✅ FAIL |
| 16 | 语料元数据写入题干 | 反例：元数据含正文 | `schema` 错误 | ✅ FAIL |
| 17 | CLI 退出码（正例 0 / 反例 1） | 正反例 | 退出码区分 | ✅ PASS |

> 复现：`python tools/validate_instances.py`（全仓 PASS）；`python -m pytest tests -q`（17 passed）。
> 全部离线、0 API、无第三方依赖（pytest 仅测试时需要）。

## 4. 收益与代价

### 4.1 收益

1. **结构问题可执行化**：缺字段/类型错/版本错/命名空间错/悬空引用从"人工看"变成"命令失败"；
2. **T/A 边界清晰**：schema 改不登记 → 失败；实例里出现 schema 关键字 → 失败；schema 写具体实例值 → 失败；
3. **可重复**：确定性 JSON、无网络、离线可跑；小仓（3 schema + 11 实例 + 1 校验器）即能演示；
4. **可回灌**：校验规则（版本注册/悬空引用/反例检测）可迁移到 math-gate 的数据/报告/知识图谱管线。

### 4.2 代价

1. **前期成本**：需要设计 schema、写 registry、写校验器（本实验约 1 人日量级）；
2. **维护成本**：schema 变更要走注册表；跨仓引用要维护 id 白名单；
3. **表达力边界**：内置校验器只是 JSON Schema 子集；复杂本体约束（基数、角色、推理）需要 OWL/SHACL 或专用推理器，本实验未覆盖；
4. **不产生"数学正确性"收益**：建模只保证结构/一致/可追溯，**不改进数学判定正确性**；
5. **小样本**：3 法则/5 知识点/2 语料/1 报告，不能代表生产规模（效果对照见 task-134）。

## 5. 与 GB/T 48000.3-2026 的方法论借鉴（名称级，不抄正文）

- **标准号/名称**：`GB/T 48000.3-2026`《标准数字化 第3部分：本体建模要求》；
- **状态/官方链接**：标准状态、发布日期、正文以**国家标准全文公开系统**为准（https://openstd.samr.gov.cn/ ）；
  本仓不下载、不复制、不转述条款正文；
- **借鉴点（方法论名称级）**：
  1. **T-box/A-box 分离**：本体结构（T）与实例数据（A）分层表达；
  2. **版本化与注册**：本体/schema 变更需版本登记与可追溯；
  3. **引用一致性**：实例间引用必须可解析（本仓用悬空引用检查落地）；
  4. **机器可校验**：本体建模结果应能被程序化校验（本仓用 JSON Schema 子集 + 规则检查落地）；
- **明确不宣称**：本仓是**借鉴性实验**，**不声称符合/满足 GB/T 48000.3-2026**，未获任何认证；
  术语/方法若与标准有差异，以标准正文为准。

## 6. 回灌 math-gate 的建议

1. **schema 迁出**：把 `eval/knowledge/*.json` 的节点/知识点结构、`REPORT-SPEC v1` 报告字段、
   领域法则（`DOMAIN-LAWS`/`DOMAIN-TAX`）定义为独立 `schema/*.schema.json` + `registry.json`，
   数据文件只做实例；
2. **实例加版本/命名空间字段**：现有知识图谱/法则/语料元数据补 `ontology_version`（或 schema_version）
   与 namespace，校验器即可检测漂移；
3. **报告校验前移**：把 REPORT-SPEC v1 最小字段 + AI 标识/免责/复核队列做成 schema 门禁（与
   `tools/report_adapter.py` 的 schema 校验互补）；
4. **反例检测进 CI**：`instance_looks_like_schema` / `schema_encodes_instance_value` / `schema_in_instances`
   这类检查成本低、收益直接，可先以测试形式加入 math-gate CI；
5. **不要过度承诺**：建模收益是"结构一致性/可追溯/可校验"，**不是数学正确率提升**；对论文/对外表述
   必须如此限定。

## 7. 边界与局限

- 合成数据（3 法则/5 知识点/2 语料/1 报告），**不代表生产分布/真实题库**；
- 内置校验器为 JSON Schema **子集**，非完整 2020-12 实现；不支持远程 `$ref`、复杂正则特性等；
- 未覆盖 OWL/SHACL/本体推理/一致性推理；未做性能/规模测试；
- 本报告只验证"可执行性"；**效果对照（缺陷捕获/检索命中）见 `docs/EFFECT-COMPARISON.md`**；
- 不宣称标准符合性、不宣称生产效果。

## 8. 复现清单

```bash
cd ontology-lab
python tools/validate_instances.py          # 全仓 PASS（exit 0）
python -m pytest tests -q                   # 17 passed（需 pytest）
```

状态：实验性、非生产；0 模型 API；离线可跑。
