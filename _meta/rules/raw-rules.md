# raw-rules.md

> **类别**：rules/（核心规则·声明性）
> **职责**：sources 命名/目录规范 + Raw 元数据 6 字段 + AI 可填边界
> **版本**：v1.0 | 2026-06-26

---

## 1. sources 目录结构（来源类型 / 日期 两级）

```
01-sources/<source_type>/<YYYY-MM>/<YYYY-MM-DD>_<source_type>_<标题>.md
01-sources/_assets/<YYYY-MM>/      ← 原始附件
```

source_type 枚举见 `source-types.md`（10 种）。

## 2. Raw 元数据 6 字段

| 字段 | 必填 | 取值 |
|---|---|---|
| `source_type` | ✅ | 10 种枚举之一 |
| `source_url` | 推荐（外部来源必填）| 来源链接 |
| `author` | 推荐 | 作者/机构 |
| `collected` | ✅ | ISO 8601 采集时间 |
| `originality` | ✅ | original / derivative / reposted |
| `language` | 可选 | zh/en/... |

扩展辅助字段：`source_id` / `title` / `source_quality` / `tags` / `summary_zh` / `original_format` / `attachment_ref`

## 2.1 Raw 的 id 字段规范 ⭐

> **背景**：原规范缺失 Raw 的 id 定义，导致 AI 用 `kb-` 前缀，与 Knowledge 同命名空间，
> 且与 lineage-rules §4 的 source_refs `raw-` 前缀对不上 → 校验误报悬空。

**Raw 必须有 `id` 字段（frontmatter），命名规范**：
```
id: "raw-<YYYYMMDD>-<序号>"
示例：id: "raw-20260622-301"
```

- **前缀**：`raw-`（与 Knowledge 的 `kb-` 前缀**严格分离**，避免命名空间冲突）
- **格式**：`raw-<日期>-<三位序号>`
- **唯一性**：全库全局唯一，不可与任何 Knowledge 的 kb-id 重复
- **与文件名关系**：id 在 frontmatter 里，**不必出现在文件名中**（文件名用 §1 的 `<日期>_<type>_<标题>` 规范）
- **被引用**：Knowledge 的 `source_refs` 引用 Raw 时，填此 `raw-` id（见 lineage-rules §4）

**校验依据**：source_refs 的值，应能在 01-sources 下某 Raw 的 frontmatter `id` 中匹配到。

## 3. AI 可填元数据边界

- AI 可填 frontmatter 全部元数据字段
- AI **不得**修改 Raw 正文（唯一真相源，见 source-of-truth.md）

## 4. 元数据校验（写入前）

- 必填字段（source_type/collected/originality）缺失且无法自动补全 → 标记 failed，提示用户
- source_url：外部来源（imported_note）缺失则提示补充

## 5. originality 判定

- `original`：第一人称原创（practice_log/原创文章）
- `derivative`：整理/翻译/摘录/分析（book_excerpt/research/competitor）
- `reposted`：完整转载第三方

## 6. pending（SQLite pending_raw 表）

- Raw 待提纯状态由 `_meta/logs.db` 的 pending_raw 表管理（非 pending.md 文件）
- 初始写入：`ingest_inbox.py` 转换时自动 INSERT
- 状态流转：`kb.py pending <raw_id> --status <processing|done|failed>`（**禁止直接写 SQL**）
- 状态流转见 `maintenance/ingestion-index-maintenance.md`
