# outputs-maintenance.md

> **类别**：maintenance/（维护流程·操作性）
> **职责**：outputs 生成/保留/清理/回流
> **版本**：v1.0 | 2026-06-26

---

## 1. 生成策略（满足任一即存）

- 引用 5 个以上知识点
- 整合/报告超 500 字
- 用户手动标记"保存"
- （简单查询/闲聊/澄清 → 不存，直接展示）

文件格式见 `../templates/output-report-template.md`（4 字段 + 正文）。

### 1.1 生成检查清单（写盘前必检）

生成 outputs 文件写盘前，必须逐项检查：

| # | 检查项 | 不通过则 |
|---|---|---|
| 1 | frontmatter 含 `generated`（ISO 8601 带时区）| 补上 |
| 2 | frontmatter 含 `query`（触发生成的用户问题原文）| 补上 |
| 3 | frontmatter 含 `source_refs`（kb_id 列表，≥1 个）| 补上 |
| 4 | frontmatter 含 `format`（answer / report / synthesis）| 补上 |
| 5 | 文件名 `output-<YYYYMMDDTHHMMSS>-<slug>.md` | 重命名 |
| 6 | 末尾来源标注用 Obsidian 双链 `[[]]`（非 computer://）| 改格式 |
| 7 | 末尾含 `> 来源：` + `> 生成时间：` | 补上 |

> ⚠️ 任何一项不通过，**不得写盘**。先修正再保存。

## 2. 保留策略

- 超 30 天 → 标记"待清理"（待校准）
- 单 domain 超 100 条 → 提示清理（待校准）
- 用户标记"保留"的不受自动清理约束
- AI 提示用户确认清理，不自动删除

## 3. 不参与检索

outputs 从检索索引排除（见 ../rules/source-of-truth.md §4）。

## 4. 引用同步

outputs 不主动同步 knowledge 变更（过程性快照）。用户可手动触发重新生成。

## 5. 回流

```
扫描 outputs 可复用内容 → 提示用户 → 确认 → 拆解为原子知识点
→ 查重 → draft → 用户定稿 active → outputs 标注"已回流，知识点id: xxx"
```

- 回流知识页 originality=derivative
- source_refs 用 output- 前缀（见 ../rules/lineage-rules.md §4）
- 同源多知识点互相建 related

---

## 记忆读写清单

- 生成：读 knowledge向量(source_refs)；写 outputs文件、log_entries（不写知识资产向量）
- 回流：读 knowledge向量(查重)；写 knowledge知识页、knowledge向量、YAML、outputs标注、log_entries
- Harness 管控点：outputs 不参与检索；回流需用户确认 + source_refs 用 output- 前缀
