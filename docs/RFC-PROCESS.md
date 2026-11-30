# ontology-lab 版本与 RFC 变更流程

> 治理 backlog P1 落地：SemVer + RFC 五步 + 发布检查清单（实验仓最小流程）。
> **不复制《GOALSONG 本体论纲》正文**；流程为通用工程实践的最小实现。

## 1. 版本号（SemVer）

ontology_version 形如 `onto-YYYY.MM[.PATCH]`；schema 版本用 `MAJOR.MINOR.PATCH`。

| 变更类型 | 示例 | 版本影响 |
|---|---|---|
| 删除类/属性、改 Domain/Range 致旧实例失效 | 删除 `corpus` 字段、改 `ontology_ref` 结构 | **MAJOR** + ontology 主版本 |
| 新增类/属性/关系/约束（向后兼容） | 新增 schema、新增可选字段 | **MINOR** + ontology 次版本 |
| 修标签/注释/约束措辞（不含语义破坏） | 修正 description、调整 minLength | **PATCH** |
| 仅文档/测试/流程 | README、测试、checklist | 不升 ontology 版本，可 PATCH registry |

> 规则：**不兼容变更必须提供迁移方案**（受影响实例数、迁移脚本/步骤）；未提供不得发布。

## 2. RFC 五步流程

1. **提案**：复制 `docs/rfc/TEMPLATE.md` 到 `docs/rfc/RFC-YYYYMMDD-<slug>.md`，写清背景/变更类型/预期效果；
2. **影响分析**：按模板第 4 节列出受影响的 schema/实例/测试/脚本/消费方，并跑验证命令；
3. **评审**：本体 Owner + 至少 1 名评审人；记录结论（通过/修改/拒绝）；
4. **灰度**：在临时分支/复制环境跑 `validate_instances.py`、`release_check.py`、全量测试；观察无异常；
5. **发布**：合并主分支，更新 `CHANGELOG.md` 与 `schema/registry.json`，打 Git tag（`git tag -a vX.Y.Z -m ...`）。

## 3. 发布前检查清单（必须全过）

```bash
python tools/validate_instances.py      # 实例/schema 校验 exit 0
python tools/release_check.py           # R1-R9 全 PASS
python tools/health_metrics.py          # 输出报告（消费/生态 N/A 标注）
python tools/governance_check.py        # G1-G8 全 PASS
python -m pytest -q                     # ontology-lab 全量测试
```

发布产物：schema 文件、registry.json、CHANGELOG、测试/报告（实验仓不发布数据正文）。

## 4. 变更通知与回滚

- **通知**：发布说明写"变更内容/原因/影响范围/迁移步骤/生效版本"；消费方（如有）逐条通知；
- **回滚**：保留上一版本 tag；回滚 = 恢复上一 tag + 重新运行发布检查；已发布版本不回写（只新增）；
- **记录**：RFC 文档 + CHANGELOG + tag 三者必须对应同一版本号。

## 5. 与本仓其他文档的关系

- `docs/GOVERNANCE-CHECKLIST.md`：启动/构建/运营阶段检查项；
- `docs/CONSUMER-FEEDBACK.md`：消费方反馈如何进入 RFC（反馈→分类→RFC→发布→回应）；
- `docs/GOVERNANCE-P2-TODO.md`：暂不实施的 P2 治理项。
