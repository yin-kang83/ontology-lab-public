# WATCHDOG-DESIGN：T-box 规则 + A-box 事实的看门狗（fail-closed 四决策）

> 任务：task-135（独立实验仓 ontology-lab）。**实验性、非生产**；离线 **0 API**；
> 示例规则明显简化、**仅作方法论验证，不构成税务/会计/法律意见**；不宣称任何标准符合性。
> 本文只概括所参考讨论中的观点，**不引用/不复制他人文章原文**。

## 0. TL;DR

| 项 | 内容 |
|---|---|
| 目标 | 在 T-box（规则/本体）与 A-box（抽取事实）分离的基础上，加一个 **Watchdog**：对"规则 + 事实 + 断言"做 fail-closed 检查 |
| 输入 | T-box 规则：`examples/rules/simple_rules.json`（同构 `schema/domain_law.schema.json`）；A-box 事实：`examples/facts/facts_cases.json`（模拟 LLM 抽取） |
| 决策 | **ALLOW / ALLOW_WITH_WARNING / REVIEW / BLOCK**（四决策严格区分；REVIEW≠BLOCK；不抛异常） |
| 正反例 | **16 例**：ALLOW 4 / ALLOW_WITH_WARNING 4 / REVIEW 4 / BLOCK 4（含规则非法、版本未注册、断言不符、PII、禁止用途、缺输入、unknown 证据、低置信、缺容差） |
| 审计 | append-only JSONL（`examples/out/watchdog_audit.jsonl`；简易 hash 链 prev/audit_id；含 AI 标识/免责/复核标记） |
| 测试 | `tests/test_watchdog_demo.py` **10 项**（四决策/REVIEW≠BLOCK/fail-closed 不抛/规则校验/审计字段与 hash 链/append 语义/PII/边界/无网络） |
| 边界 | 示例规则明显简化；不构成税务/会计意见；不宣称标准符合；不引用文章原文；不宣称"彻底终结幻觉" |

## 1. 背景与设计目标

所参考的讨论提出方向：**T-box（规则/本体）与 A-box（事实）分离**，再用"看门狗"对 LLM 抽取的
事实做检查/熔断。我们认同方向，但需要**规范化落地**：不能把"看门狗"写成只会抛异常的黑盒，
也不能把"REVIEW（信息不足）"和"BLOCK（明确违反）"混为一谈，更不能宣称因此"彻底终结幻觉"。

Watchdog 的设计目标：

1. **规则可版本化**：T-box 规则先过 schema + registry（版本/命名空间）校验，规则本身不合法 → BLOCK；
2. **事实可审计**：A-box 事实带来源/置信度/证据哈希，决策记录到 append-only 审计 JSONL；
3. **四决策 fail-closed**：能判定才 ALLOW；有弱证据给 ALLOW_WITH_WARNING；判不了 → REVIEW（交人工）；
   明确违反 → BLOCK；任何内部异常 → BLOCK（internal_error），**不向外抛异常**；
4. **边界诚实**：示例规则简化、非生产；不构成专业意见；不宣称标准符合或"消灭幻觉"。

## 2. 架构与流程

```
T-box 规则 (schema/domain_law.schema.json 同构)          A-box 事实 (LLM 抽取 / 结构化输入)
        │                                                        │
        ▼                                                        ▼
 validate_instances.validate_jsonschema                  结构/必填/敏感数据检查
 + registry(版本/命名空间)                                  + 置信度/证据等级/容差
        │                                                        │
        └──────────────► Watchdog（fail-closed） ◄───────────────┘
                                │
                 ┌──────────────┼──────────────┬──────────────┐
                 ▼              ▼              ▼              ▼
              ALLOW      ALLOW_WITH_WARNING  REVIEW          BLOCK
                 └──────────────┴──────────────┴──────────────┘
                                │
                                ▼
                   审计 JSONL（append-only；hash 链；AI 标识/免责/复核）
```

### 2.1 四决策语义（严格区分）

| 决策 | 触发（本演示的实现） | 含义 | 下游动作 |
|---|---|---|---|
| **ALLOW** | 规则合法 + 事实齐全/高置信 + 断言在容差内 + 无警告 | 检查通过 | 可继续（仍需常规复核策略） |
| **ALLOW_WITH_WARNING** | 通过但存在容差比较（C 级）、低置信抽取（0.4–0.7）、显式简化规则标记 | 通过但需提示 | 可继续 + 提示/人工注意 |
| **REVIEW** | 缺必填输入、unknown 证据等级、低置信（<0.4）、断言缺失、C 级缺 tolerance、计算不可用 | **无法判定**，交人工复核 | **不得自动放行，也不得当成违反** |
| **BLOCK** | 规则非法（schema/版本未注册/命名空间）、断言不符、PII/敏感数据、禁止用途（如要求真实税务建议）、内部异常 | **明确违反** | 熔断/拒绝并记录 |

> 关键约束：**REVIEW 与 BLOCK 不得混用**（信息不足 ≠ 违反）；**不得只抛异常**（所有路径都落到四决策之一）；
> 任何未预期异常在 `evaluate()` 中捕获并记为 **BLOCK + `internal_error`**。

### 2.2 规则版本治理

- 规则必须通过 `schema/domain_law.schema.json` 校验（缺字段/参数空/公式空 → BLOCK）；
- `ontology_version` 必须已在 `schema/registry.json` 注册（未注册 → BLOCK）；
- `namespace` 必须已注册且 `law_id` 以其为前缀（否则 BLOCK）；
- 这意味着"改规则"必须先登记版本/命名空间——避免规则漂移导致"看门狗"本身不可审计。

## 3. 与本项目的映射

| 本项目机制 | Watchdog 中的落地 |
|---|---|
| **fail-closed**（M0/预注册/BLOCK 降级等） | 默认不放行：判不了 → REVIEW；明确违反/内部异常 → BLOCK；只有全部通过才 ALLOW |
| **证据分级 A/B/C/unknown**（DOMAIN-LAWS） | A/B 可判定（C 仅容差）；**unknown → REVIEW**（不装懂、也不当违反） |
| **审计链**（Report audit_id/audit_chain） | 审计 JSONL 每条含 `audit_id` 与 `prev`（简易 hash 链），append-only 语义；演示版非生产级审计实现 |
| **REPORT-SPEC v1 最小子集** | 审计记录含 `schema_version/tool/tool_version/ai_generated(marker)/disclaimer/review_required/audit_id`；映射到 REPORT-SPEC 的 AI 标识/免责/复核队列/审计字段 |
| **REVIEW 与 BLOCK 分离**（REPORT-SPEC/COMPLIANCE） | 决策码固定四类；`review_required=true` 仅对 REVIEW/BLOCK；REVIEW 不得自动放行 |
| **数据合规**（EXTERNAL-DELIVERY-POLICY） | 事实含 PII/密钥 → BLOCK；示例不含教材/真题/客户数据；规则引用只保留元数据 |

## 4. 对参考讨论的批判性吸收（只概括观点，不引用原文）

### 4.1 一致点（采纳方向）

1. **T-box 与 A-box 分离**：规则/本体与实例/事实分层存放，规则可版本化、实例可审计；
2. **"看门狗/熔断"思想**：LLM 输出的事实/结论在进入下游前由确定性检查拦截，而不是直接信任；
3. **"实例当本体"是常见误区**：把具体数据写进规则/本体、或把规则文件当数据用，会破坏边界——
   本仓用 `instance_looks_like_schema` / `schema_encodes_instance_value` 等反例检测落地；
4. **规则层要独立于模型**：看门狗不依赖 LLM 自证，规则/校验可离线复跑。

### 4.2 谨慎点（规范化处理）

1. **规则版本治理**：文章式示例常忽略"规则改版后旧结果是否有效"；本仓强制 registry 版本/命名空间，
   未注册即 BLOCK；
2. **unknown 与 REVIEW**：判不了不等于违反——本仓把"信息不足/未知证据"统一到 REVIEW，交人工复核；
   不得把 unknown 静默 ALLOW，也不得一律 BLOCK（会滥用熔断、掩盖可修复问题）；
3. **数据合规**：事实抽取可能带入 PII/客户数据/密钥；看门狗必须做敏感数据检查（BLOCK），
   规则/审计记录也不得含受限正文；
4. **不能宣称"彻底终结幻觉"**：看门狗只校验"规则内可判定"的结构/断言；规则外、语义歧义、
   错误前提（garbage-in）仍可能通过；本仓明确不宣称"消灭幻觉/保证正确"；
5. **税务规则简化风险**：文章式示例常把复杂税制简化为单公式；本仓示例明确标注"简化教学示例、
   非生产、非税务建议"，只做方法论验证，不用于真实业务；
6. **审计可追溯但非生产级**：演示版 hash 链是简化实现；生产需正式审计链/权限/保留策略。

## 5. 边界声明（必须随演示/文档一起陈述）

1. **示例规则明显简化**，仅用于方法论验证；**不构成税务、会计、法律或投资意见**，不得用于真实业务；
2. **不宣称标准符合性**（与 GB/T 48000.3-2026 等标准仅为方法论方向借鉴；未引用条款正文、不写"符合"）；
3. **不引用/复制参考文章原文**：本文只概括观点并做批判性说明；
4. **不宣称"彻底终结幻觉"或"零错误"**：看门狗只覆盖规则内可判定问题；REVIEW/BLOCK 仍需人工处置；
5. 本仓实验性、非生产；0 API、离线；示例/审计为合成演示数据，不含教材/真题/客户数据。

## 6. 运行与复现

```bash
cd ontology-lab
python examples/watchdog_demo.py            # 16 例演示；写 examples/out/watchdog_audit.jsonl（append-only）
python examples/watchdog_demo.py --json     # JSON 输出
python -m pytest tests/test_watchdog_demo.py -q   # 10 项测试（需 pytest）
```

预期：决策计数 **ALLOW 4 / ALLOW_WITH_WARNING 4 / REVIEW 4 / BLOCK 4**，全部与示例期望一致。

## 7. 后续（如要产品化）

1. 规则 schema 扩展：规则版本兼容性/迁移、条件表达式 DSL、参数单位校验；
2. 审计链升级：正式 append-only 存储、签名、保留/访问控制；
3. 与 math-gate REPORT-SPEC 报告链对齐：把 Watchdog 决策写进报告 `review_queue`/`verdict` 扩展；
4. 反事实/覆盖率：规则覆盖不足的 unknown 比例统计（诚实报告，不宣称降低幻觉）；
5. 数据合规：事实抽取的 PII/客户数据检测与脱敏流程接入。

---

*一句话：看门狗的价值是"把规则内可判定问题变成 fail-closed 门禁与可审计记录"，
不是"保证模型永远正确"；示例仅供方法论验证，不构成任何专业意见。*
