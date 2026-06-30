# ingestion-index-maintenance.md

> **类别**：maintenance/（维护流程·操作性）
> **职责**：pending_raw（待提纯清单）维护 + 状态流转
> **版本**：v1.0 | 2026-06-26

---

## 1. pending_raw 表

Raw 待提纯状态由 `_meta/logs.db` 的 `pending_raw` 表管理（SQLite，非 Markdown 文件）。

## 2. 状态流转

```
pending（待提纯）→ processing（提纯中）→ done（已入库）
                                      ↘ failed（失败，提示用户）
                                      ↘ skipped（跳过）
```

完整状态枚举见 pending_raw 表定义（CHECK 约束）。

## 3. 维护动作

| 时机 | 动作 | 命令 |
|---|---|---|
| inbox→sources 转换后 | 写入 pending_raw，status=pending | `ingest_inbox.py` 自动完成 |
| 提纯开始 | status=processing | `kb.py pending <raw_id> --status processing` |
| 入库定稿 | status=done | `kb.py pending <raw_id> --status done` |
| 校验失败 | status=failed | `kb.py pending <raw_id> --status failed` |

> ⚠️ **禁止直接写 SQL 操作 pending_raw 状态**——必须经 `kb.py pending`，它会自动写 log_entries 记录状态流转。ingest_inbox.py 的初始写入（INSERT）是唯一例外。

## 4. 状态查询用途

- 提纯时：读 pending_raw 找待提纯 Raw
- 巡检时：滞留（pending 超期）+ failed 积压
- INDEX：待办积压数统计

---

## 记忆读写清单

- 读：pending_raw
- 写：pending_raw（初始写入由 `ingest_inbox.py`；状态流转由 `kb.py pending`，**不直接写 SQL**）
- Harness 管控点：每次状态变更必须落库（kb.py pending 自动写 log_entries），供巡检查滞留/积压
