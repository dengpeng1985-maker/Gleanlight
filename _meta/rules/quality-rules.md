# quality-rules.md

> **类别**：rules/（核心规则·声明性）
> **职责**：质量三维度量 + 度量方式 + 成熟度推导 + valid_until 时效
> **版本**：v1.0 | 2026-06-26

---

## 1. 质量三维度量（0-100 整数）

| 维度 | 含义 |
|---|---|
| `completeness` | 完整度（必填/强制分节是否齐全、血缘是否完整）|
| `confidence` | 置信度（见 §2 计算）|
| `freshness` | 时效性（基于 updated / valid_until）|

## 2. confidence 计算（加权）

| 维度 | 权重 | 计算 |
|---|---|---|
| 来源可信度 | 25% | source_quality high→100/medium→70/low→40 |
| 来源原创性 | 10% | original→100/derivative→80/reposted→60 |
| 验证状态 | 25% | verified→100/pending→60/disputed→30 |
| 冲突状态 | 25% | none→100/detected→50/reviewing→70/resolved→90 |
| AI 自评 | 15% | 0-100 |

## 3. 成熟度推导（maturity，自动推导）

| maturity | 条件（参考）|
|---|---|
| `seedling` | 新建/不完整（completeness 低）|
| `growing` | 完善中，质量提升 |
| `evergreen` | 高质量稳定（三维度均达标且存在≥90天）|
| `decay` | 过时（freshness 低/valid_until 过期）|

> maturity 由质量度量自动推导，重构（拆分/合并）时 created 继承、存在天数不归零。

## 4. 度量方式

- 自动推：可计算维度（completeness/freshness）自动算
- 触发复核：confidence 低/冲突/到期 → 触发人工复核
- 度量阈值待校准（纳入参数自校准巡检）

## 5. valid_until 时效声明

- 取值：`YYYY-MM-DD` / `null`（长期有效）/ `unknown`
- 到期处理：巡检检测过期 → freshness 降级 → 可能触发 decay

## 6. 巡检机制

详见 `maintenance/maintenance-rules.md`（定期/变更/参数自校准巡检）。
