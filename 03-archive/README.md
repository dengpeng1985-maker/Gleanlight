# 03-archive · 归档层

> 数据流向：inbox(00) → sources(01) → knowledge(02) → **archive(03)** / outputs(04)

## 职责

- 存放修剪/废弃/被取代的知识页，**可恢复**
- 不物理删除（保留追溯）
- 仅元数据参与检索（标题/aliases/摘要），不索引正文——"能发现有这个归档知识，但不污染正文检索"

## 结构

```
03-archive/
  └── <domain>/
      └── kb-*.md   ← 含归档4字段：archived_date/archived_reason/original_path/superseded_by
```

## 归档原因（archived_reason）

`split`（拆分）/ `merge`（合并）/ `deprecated_timeout`（废弃超时）/ `superseded`（被取代）

## 恢复机制

移回原路径 → 清除归档字段 → status=draft → 重建正文向量

## 对应规则

- 维护：`../_meta/maintenance/wiki-page-lifecycle.md`
- 冷热分离：archive 可分 cold/ 子目录
