# meta-records-maintenance.md

> **类别**：maintenance/（维护流程·操作性）
> **职责**：SQLite 日志表维护（追加/归档/追溯）
> **版本**：v1.0 | 2026-06-26

---

## 1. 日志表（_meta/logs.db）

| 表 | 用途 |
|---|---|
| `log_entries` | 操作日志（操作历史记忆）|
| `log_entries_archive` | 90 天迁移归档表 |
| `search_log` | 检索日志（hit_kb_ids）|
| `pending_raw` | 待提纯状态（见 ingestion-index-maintenance.md）|

## 2. 日志追加

每个操作（清洗/提纯/归档/检索...）执行层完成后写 `log_entries`：
- operation_type、target_id、status、details(JSON)、timestamp、vector_sync_status

> Harness 管控：AI 不能只写文件不写日志。

## 3. 归档（90 天）

- log_entries 中超 90 天记录 → 迁移到 log_entries_archive（同库表迁移，非文件）
- 归档表记录超 1 年 → 删除
- 迁移脚本：`scripts/archive_logs.py`

## 4. 追溯

- 按 target_id 查某知识页的全部操作历史
- 按 timestamp 查时间段操作
- 性能/成本日志同库（检索性能、token 成本）

---

## 记忆读写清单

- 读：log_entries（追溯查询）
- 写：log_entries（追加）、log_entries_archive（90 天迁移）
- Harness 管控点：AI 不能只写文件不写日志
