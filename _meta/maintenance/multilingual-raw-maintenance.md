# multilingual-raw-maintenance.md

> **类别**：maintenance/（维护流程·操作性）
> **职责**：多语言 Raw 处理
> **版本**：v1.0 | 2026-06-26

---

## 1. 多语言处理原则

- 检测语言，写入 `language` 字段（zh/en/ja/...）
- **保留原文正文**（不翻译替换，唯一真相源）
- 外文素材（language != zh）：AI 生成中文摘要 `summary_zh`（≤200 字）
- 中文素材：不生成 summary_zh

## 2. 处理流程（嵌入清洗流程）

```
检测语言 → 写 language 字段
  → 若非中文：生成 summary_zh（保留原文）
  → 若中文：跳过 summary_zh
```

## 3. 检索支持

- summary_zh 参与向量化，支持中文查询命中外文素材
- 原文正文同样向量化（跨语言检索由 multilingual-e5-large 多语言能力支持）

## 4. Raw→Knowledge 语言转换（提纯规则）

- 英文 raw 提纯至 knowledge 层时，**正文主体翻译为中文**
- 英文专有概念/术语（如 RAG、MCP）保留原词，首次出现附中文说明
- 代码/命令/配置片段保留原文，加中文注释
- Raw 层（01-sources）保留原文不动（真相源不翻译）

---

## 记忆读写清单

- 读：无（嵌入清洗流程）
- 写：YAML（language、summary_zh）、sources向量（summary_zh 参与向量化）
- Harness 管控点：保留原文正文，非中文必须生成 summary_zh
