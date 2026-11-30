# ontology-lab 治理检查清单（启动 / 构建 / 运营）

> 治理 backlog P1 落地（源自《GOALSONG 本体论纲》阅读的可执行改进项；**只借流程，不抄正文**）。
> 定位：**实验仓**治理基线；人工项需签核，可自动项由脚本校验（见各表"证据/命令"）。
> 通过定义：`python tools/governance_check.py` 退出 0（自动项全过）+ 人工项逐项勾选。

## 启动阶段（新本体/新域从 0 到 1）

| # | 检查项 | 通过标准 | 证据/命令 | 负责 |
|---|---|---|---|---|
| 1.1 | 场景锁定 | 明确 1 个最小业务闭环（写 1 段目标+边界） | 文档/RFC 草案 | 业务方 |
| 1.2 | 最小对象集 | 只建参与闭环的对象；不建"大而全" | schema 变更评审记录 | 本体 Owner |
| 1.3 | 术语与标准复用 | 列出复用来源（已有 schema/标准名称，仅元数据） | RFC 模板"术语复用"节 | 本体工程师 |
| 1.4 | 版本登记 | registry 有当前 ontology_version + schema 版本 | `python tools/release_check.py`（R3/R4） | 本体工程师 |
| 1.5 | 数据源/许可 | 数据来源与许可明确；无未授权正文 | 实例 `synthetic/license` 字段 | 作者 |
| 1.6 | 成功标准 | 有可量化标准（如校验通过/孤儿比例/覆盖） | 健康度报告基线 | 业务方 |

## 构建阶段（建模、校验、发布前）

| # | 检查项 | 通过标准 | 证据/命令 | 负责 |
|---|---|---|---|---|
| 2.1 | 需求规格 | 变更范围/不做清单已确认 | RFC（`docs/rfc/TEMPLATE.md`） | 本体 Owner |
| 2.2 | 概念模型 | schema 只定义结构，不含实例值 | `validate_instances.py`（schema_encodes_instance_value=0） | 本体工程师 |
| 2.3 | 语义模型 | 所有实例通过 schema 校验 | `python tools/validate_instances.py` exit 0 | 本体工程师 |
| 2.4 | 实例版本引用 | 实例均带 `ontology_ref{id,version}` 且解析成功 | `python tools/release_check.py`（R6） | 本体工程师 |
| 2.5 | 目录分离 | schema/ 与 instances/ 不混放 | release_check R9 / governance_check G8 | 本体工程师 |
| 2.6 | 测试 | 本体/校验/治理测试全绿 | `python -m pytest -q`（ontology-lab） | 作者 |
| 2.7 | 发布检查 | 发布检查清单 PASS | `python tools/release_check.py` | 发布负责人 |
| 2.8 | CHANGELOG | 记录当前版本变更 | `CHANGELOG.md` 含当前 ontology_version | 发布负责人 |

## 运营阶段（发布后持续治理）

| # | 检查项 | 通过标准 | 证据/命令 | 负责 |
|---|---|---|---|---|
| 3.1 | 版本发布流程 | 按 SemVer + RFC 流程发布 | `docs/RFC-PROCESS.md` + Git tag | 发布负责人 |
| 3.2 | 健康度体检 | 结构/语义/质量指标报告生成；消费/生态明确 N/A | `python tools/health_metrics.py` | 本体 Owner |
| 3.3 | 孤儿概念审计 | 孤儿实例比例 ≤ 参考阈值 20%（实验仓）；有处置记录 | 健康度报告 + 评审记录 | 本体 Owner |
| 3.4 | 消费方反馈闭环 | 反馈按模板登记、分类、回应 | `docs/CONSUMER-FEEDBACK.md` + Issue 模板 | 维护者 |
| 3.5 | 变更影响分析 | RFC 记录受影响 schema/实例/测试/消费方 | RFC"影响分析"节 | 本体工程师 |
| 3.6 | 文档/权限 | 文档可追溯；访问权限符合许可 | 仓库/README 检查 | 维护者 |
| 3.7 | P2 待办审查 | P2 TODO 定期评审（不承诺排期） | `docs/GOVERNANCE-P2-TODO.md` | Lead/Owner |

## 一键校验

```bash
python tools/validate_instances.py     # 实例/schema 校验（exit 0/1）
python tools/release_check.py          # 发布/版本检查（R1-R9）
python tools/health_metrics.py         # 健康度最小指标（输出/JSON）
python tools/governance_check.py       # 本清单自动项（G1-G8）
python -m pytest -q                    # 全量测试
```

> 说明：健康度阈值是**实验仓参考值**，不是企业生产经验值，也不对外宣称"达标/合规"。
