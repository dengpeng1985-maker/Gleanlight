# maintenance-rules.md

> **类别**：maintenance/（维护流程·操作性）
> **职责**：维护流程入口路由 + 巡检触发与范围
> **版本**：v1.0 | 2026-06-26

---

## 1. 维护流程路由

所有维护/巡检任务的入口。按子流程路由：

| 子流程 | 文件 |
|---|---|
| 知识页生命周期（提纯/更新/归档/恢复）| wiki-page-lifecycle.md |
| 知识页重构（拆分/合并）| wiki-page-refactor.md |
| 导航维护（INDEX/MOC）| navigation-maintenance.md |
| pending 维护 | ingestion-index-maintenance.md |
| 日志维护 | meta-records-maintenance.md |
| outputs 维护 | outputs-maintenance.md |
| Raw 清洗 | raw-maintenance.md / multilingual-raw-maintenance.md |
| 影响分析 | impact-analysis.md |
| 冲突解决 | conflict-resolution.md |
| 大小检测 | page-size-rules.md |
| 附件维护 | asset-maintenance.md |

## 2. 巡检触发

| 触发 | 方式 |
|---|---|
| 定期巡检 | 定时调度（cron）|
| 变更巡检 | AI 操作知识页后内联触发 |
| 参数自校准 | 基于 log/search_log 反馈分析 |

## 3. 巡检项

含 status/maturity 一致性、向量同步、断链、孤儿附件、滞留检测、MOC 链接数、修剪判据、冲突检测、参数校准等（见 §4 各子流程文件）。

## 4. 关键决策需确认

修剪、冲突解决、归档、冷热分离、规则更新 → 用户确认（见 ../../AGENTS.md D 双重门）。

---

## 记忆读写清单

- 读：knowledge向量metadata、log_entries（SELECT 分析失败率/规则违反次数）、search_log、向量一致性
- 写：YAML状态字段、knowledge向量、log_entries；规则修正 → 写 rules/对应文件（反馈回路）
- Harness 管控点：巡检不只输出问题清单，还要生成治理指标 + 规则修正建议；关键决策需用户确认
