# CHANGELOG（ontology-lab）

> 版本记录：每次发布必须更新本文件与 `schema/registry.json`，并打 Git tag。
> 格式：`## <ontology_version> - <日期> - <类型>`；类型 MAJOR/MINOR/PATCH/治理。

## onto-2026.11 - 2026-11-16 - 治理 P2（消费/生态最小指标 + TAV 边界 + 版本历史检查）

- **健康度增强**：`tools/health_metrics.py` 增加消费方/生态最小指标（可选本地 `var/telemetry/consumers.json`、
  `ecosystem.json`；无数据标 **N/A、不造数**），并增加 `stale_version_ref_count/ratio`（引用非当前版本的实例数/比例）；
- **版本引用一致性**：validator 新增 `ontology_ref_version_registered` 检查——实例 `ontology_ref.version`
  必须存在于 registry 的**版本历史**（不只当前版本）；新增错误码 `ontology_ref_version_missing`；
- **TAV 边界**：`docs/TAV-SCOPE-NOTE.md`——本体治理 ≠ 智能体身份/能力/价值可信（TAV）；名称级引用、不复制正文、
  不宣称标准符合性；
- 新增测试 9 项；全量测试 62+；健康度 WARN 如实报告（孤儿实例比例/陈旧版本引用）。
- 不改 math-gate 判定权；不复制外部正文；0 API。

## onto-2026.11 - 2026-11-16 - 治理基线（P0/P1）

- **P0 治理**：实例强制 `ontology_ref{id,version}`（与 registry 注册版本一致）；新增 `schema/registry.schema.json`
  强化 registry 结构；`schema/` 与 `instances/` 目录分离校验；语料元数据正式化为 `schema/corpus.schema.json`
  （registry 注册 corpus 1.0.0）；新增 `tools/release_check.py`（R1-R9）。
- **P1 治理**：`tools/health_metrics.py`（结构/语义/质量最小指标；消费/生态 N/A 不造数）；
  `tools/governance_check.py` + `docs/GOVERNANCE-CHECKLIST.md`（启动/构建/运营）；
  `docs/RFC-PROCESS.md` + `docs/rfc/TEMPLATE.md`；`docs/CONSUMER-FEEDBACK.md` + Issue 模板；
  `docs/GOVERNANCE-P2-TODO.md`（P2 留档）。
- **校验器**：新增 checks `registry_schema_valid` / `schema_dir_layout` / `instance_ontology_ref`；
  全部实例补 `ontology_ref`；schemas 增加 `ontology_ref` 属性；测试同步。
- 不改 math-gate 判定权；不复制外部书籍正文；0 API。

## onto-2026.11 - 2026-11-16 - 初始版本

- 初始 T-box：`domain_law` / `knowledge_point` / `report` 三个 schema + 版本注册；
- 实例：3 laws / 5 knowledge_points / 2 corpus / 1 report（合成）；
- `tools/validate_instances.py`（13 类检查）；测试初始集。
