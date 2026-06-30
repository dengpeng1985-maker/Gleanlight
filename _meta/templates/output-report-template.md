# output-report-template.md

> **类别**：templates/（模板）
> **职责**：outputs 文件的 4 字段元数据 + 正文结构
> **版本**：v1.1 | 2026-06-29

---

> ⛔ **生成 outputs 前必读本模板**。生成的文件必须同时满足以下 3 项硬性要求，缺一不可：
> 1. **frontmatter 4 字段齐全**：`generated`（ISO 8601）、`query`（用户问题原文）、`source_refs`（kb_id 列表）、`format`（answer/report/synthesis）
> 2. **文件名规范**：`output-<YYYYMMDDTHHMMSS>-<slug>.md`（如 `output-20260629T210000-医疗信息化调研规范.md`）
> 3. **末尾来源标注**：用 Obsidian 双链 `[[]]` 格式（非 computer:// 链接），加 `> 来源：` 前缀 + `> 生成时间：`

---

## 1. outputs 文件结构

outputs 文件 = 4 字段元数据（YAML frontmatter）+ Markdown 正文。

```markdown
---
generated: "2026-06-26T14:30:00+08:00"   # 生成日期（ISO 8601）
query: "<触发生成的用户问题原文>"          # 用户查询
source_refs:                              # 基于哪些 knowledge 知识点生成
  - "kb-20260625-001"
  - "kb-20260625-002"
format: "report"                          # answer（回答）/ report（报告）/ synthesis（整合）
---

# <报告标题>

## 概述
<回答/报告主体内容>

## <分节...>
...

---
> 来源：本文基于知识库 N 个知识点生成：[[kb-20260628-200001_向量数据库|向量数据库]]、[[kb-xxx_标题|标题]]...（用真实完整文件名，图谱可解析）
> 生成时间：<generated>
```

## 2. 字段说明

| 字段 | 必填 | 说明 |
|---|---|---|
| `generated` | ✅ | 生成日期 |
| `query` | ✅ | 触发生成的用户问题 |
| `source_refs` | ✅ | 引用的 knowledge 知识点 id 列表（output 来源前缀 `output-` 见 ../rules/lineage-rules.md）|
| `format` | ✅ | answer / report / synthesis |

## 3. 生成策略（满足任一即存）

| 条件 | 是否存 outputs |
|---|---|
| 引用 5 个以上知识点 | ✅ 存 |
| 回答长度超过 500 字的整合/报告 | ✅ 存 |
| 用户手动标记"保存" | ✅ 存 |
| 简单查询/闲聊/澄清 | ❌ 不存，直接展示 |

> 阈值待校准。

## 4. 约束

- outputs **不参与检索**（从索引排除）
- outputs 是**过程性快照**，不主动同步 knowledge 变更
- 命名：`output-<YYYYMMDDTHHMMSS>-<slug>.md`
- 回流为知识需走标准入库流程（见 ../maintenance/outputs-maintenance.md），回流后标注"已回流，知识点 id: xxx"
- 保留策略：超 30 天标记"待清理"，单 domain 超 100 条提示清理（待校准）

---

*文档结束*
