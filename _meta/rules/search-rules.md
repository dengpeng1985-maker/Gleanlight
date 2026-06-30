# search-rules.md

> **类别**：rules/（核心规则·声明性）
> **职责**：可检索维度 + tags 半受控管理 + 检索引擎接口
> **版本**：v1.0 | 2026-06-26

---

## 1. 可检索维度

| 维度 | 保证方式 | 强制级别 |
|---|---|---|
| YAML 元数据 | id/type/domain/status/tags 必填 | 必填 |
| `aliases` | 标题与常见叫法不一致时必填 | **强制**（检索第一道保险）|
| summary | 50-150 字语义化摘要，含关键词 | 必填 |
| 正文向量 | intfloat/multilingual-e5-large dense + Qdrant/bm25 sparse | 自动 |

## 2. tags 半受控管理

- 维护"推荐标签集"作为首选，不禁止新增
- 新增标签时 AI 提示"是否与现有标签近义"（tags_vectors 近义检测，score>0.85）
- 定期巡检合并近义标签
- tags 只做跨领域横向主题串联（如 #AI协作），不承担分类（那是 type/domain 的事）

## 3. 检索引擎（混合检索）

- 向量检索（dense 语义）+ BM25（sparse 关键词），RRF 融合
- metadata 过滤：type/status/domain/maturity
- 检索范围约束：status=active，排除 outputs，archive 仅元数据（见 source-of-truth.md §4）
- 渐进披露读取（见 progressive-disclosure.md）

## 4. 检索参数（待校准）

| 参数 | 默认 | 备注 |
|---|---|---|
| dense/sparse 权重 | 各 50% | 待校准 |
| 相关性阈值 | 高>0.7 / 中0.5-0.7 / 低<0.5 | 待校准 |
| top-k | metadata 召回 20，正文读 5 | 待校准 |

## 5. 检索日志

检索写入 `search_log` 表（hit_kb_ids），供修剪判据 + 反馈分析。
