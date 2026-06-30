# 04-outputs · AI 产出层

> 数据流向：inbox(00) → sources(01) → knowledge(02) → archive(03) / **outputs(04)**

## 职责

- 存放 AI 基于 knowledge 生成的过程性产物：单次回答、报告、整合内容
- **不沉淀、可清理**；是过程性快照
- **不参与检索**（从索引排除）

## 文件结构

- 命名：`output-<YYYYMMDDTHHMMSS>-<slug>.md`
- 4 字段元数据：`generated` / `query` / `source_refs` / `format`(answer/report/synthesis)

## 生成策略（满足任一即存）

- 引用 5 个以上知识点
- 整合/报告超 500 字
- 用户手动标记"保存"

## 保留策略

- 超 30 天标记"待清理"，单 domain 超 100 条提示清理（待校准）
- 用户标记"保留"的不受自动清理约束

## 回流

outputs 中可复用知识 → 用户确认 → 拆解为原子知识点 → 查重 → draft → active

## 对应规则

- 模板：`../_meta/templates/output-report-template.md`
- 维护：`../_meta/maintenance/outputs-maintenance.md`
