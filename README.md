# ontology-lab（实验性 · 非生产）

> **独立实验仓**：验证 **T-box（本体/schema）与 A-box（实例/知识图谱）分离**的最小可执行方案。
> **状态：实验性、非生产、不宣称任何标准符合性/认证**；**离线、0 模型 API**；
> 全部示例为**自拟合成数据**，不含教材/真题/客户数据。
>
> 关联任务：task-133（本仓建立与 T/A 分离实验）；task-134（建模效果对照实验，见
> `docs/EFFECT-COMPARISON.md` 与 `tools/migrate_from_math_gate.py`）。

## 这是什么

一个独立的小实验仓，用来回答：

1. **T-box/A-box 分离**在工程上是否可执行：schema 只定义结构/约束，实例只放数据；
2. 版本注册表（registry）能否强制"schema 变更必须登记"；
3. 校验器能否同时发现：缺版本、命名空间冲突、悬空引用、**实例当 schema**、**schema 写入实例值**等缺陷；
4. 这种建模方式相对"无约束平铺文件"是否有可度量的改进（见 `docs/EFFECT-COMPARISON.md`）；
5. 治理与边界：健康度指标（消费/生态仅有本地 telemetry 时才统计，否则 N/A）、TAV 边界说明
   （本体治理 ≠ 智能体身份/能力/价值可信，见 `docs/TAV-SCOPE-NOTE.md`）。

## 目录

```
schema/       T-box：domain_law / knowledge_point / report 三个 JSON Schema + registry.json（版本注册表）
instances/    A-box：laws(3) / knowledge_points(5) / corpus(2) / reports(1)，全部自拟合成
data/         math-gate 迁移快照（公开定义/元数据/20 条自研题查询；无教材/真题/客户数据，212.7KB）
experiments/  效果对照实验输出（results.json；root/ 等生成目录 gitignored）
tools/        validate_instances.py（校验器）、migrate_from_math_gate.py（迁移 + 效果对照实验）
tests/        校验器与迁移/对照实验测试（离线）
docs/         EXPERIMENT-REPORT.md（T/A 分离实验）、EFFECT-COMPARISON.md（效果对照实验）、
              GOVERNANCE-CHECKLIST.md / RFC-PROCESS.md / CONSUMER-FEEDBACK.md / TAV-SCOPE-NOTE.md（治理与边界）
```

## 快速开始（离线）

```bash
# 校验整个仓库（T-box/A-box、版本、命名空间、引用、反例；exit 0/1）
python tools/validate_instances.py
python tools/validate_instances.py --json

# 健康度指标（结构/语义/质量；消费/生态仅本地 telemetry 时统计，无数据 N/A）
python tools/health_metrics.py
python tools/release_check.py
python tools/governance_check.py

# 运行测试（需要 pytest；本仓不捆绑第三方依赖）
python -m pytest tests -q

# 效果对照实验（task-134）：迁移 545 实例 → 缺陷检出/召回/检索指标（离线 ~28s）
python tools/migrate_from_math_gate.py experiment --out experiments
cat experiments/results.json
```

**依赖**：Python 3.10+；校验器为内置 JSON Schema 子集实现（无第三方包）；`jsonschema` 非必需。

## 约束与纪律

- **离线**：不联网、0 API；不读取外部账号/客户数据；
- **合成数据**：示例为自拟，非教材/真题原文；
- **不宣称标准符合性**：与 GB/T 48000.3-2026 仅为**方法论名称级借鉴**（见实验报告），
  未复制标准正文、不写"符合/认证"；
- **本体治理 ≠ TAV**：本仓只做 T-box/A-box 结构治理与校验，不实现智能体身份/能力/价值可信（TAV），
  仅名称级边界说明，见 `docs/TAV-SCOPE-NOTE.md`；
- **不修改外部仓**：本仓与 math-gate 完全独立，不引用其 git 历史；迁移实验只读取公开数据文件并转成合成实例；
- **令牌/敏感信息不入库**：本仓无任何令牌、密钥、客户数据。

## 许可

- 代码：MIT（见 `LICENSE`）；
- 合成实例/文档：CC-BY-4.0（自研合成数据）；
- 引用第三方标准/资料时只保留名称/状态/官方链接等元数据，不复制正文。

> 一句话：**这是"T-box/A-box 分离"的工程可行性实验，不是生产系统，也不声称任何标准符合性。**

## 开源边界声明

本仓库为 **本体与知识组织实验框架的公开参考实现**，仅包含通用本体建模/切片/审计代码、合成实验数据与文档。

- **不含**：真实客户数据、题库、教材/准则原文、内部凭据与部署配置；
- 实验数据为合成/脱敏样例；外部知识来源不随仓库分发；
- 本仓库不构成任何专业意见；商业授权/合作请联系作者。
