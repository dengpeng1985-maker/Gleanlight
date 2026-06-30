# 01-sources · 原始资料层（S0 事实来源）

> 数据流向：inbox(00) → **sources(01)** → knowledge(02) → archive(03) / outputs(04)

## 职责

- 存放 Raw 文件（S0，事实来源），是知识库的事实依据
- AI 从 inbox 自动处理（元数据提取、重命名、多语言处理）后移入此层
- 正文只由用户维护；AI 只填 frontmatter 元数据，不碰正文（唯一真相源规则）

## 目录结构（来源类型 / 日期 两级）

```
01-sources/
  ├── article/2026-06/2026-06-26_article_标题.md
  ├── book_excerpt/...
  ├── practice_log/...
  ├── dialogue/...
  ├── reference/...
  ├── media_transcript/{video,audio,image}/...
  ├── imported_note/...
  ├── course/...
  ├── research/...
  ├── competitor/...
  └── _assets/2026-06/      ← 原始附件（PDF/图片/音视频）
```

## Raw 元数据（六字段）

`source_type`(必填) / `source_url` / `author` / `collected`(必填) / `originality`(必填) / `language`

## 对应规则

- 规则：`../_meta/rules/raw-rules.md`、`../_meta/rules/source-types.md`
- 维护：`../_meta/maintenance/raw-maintenance.md`、`multilingual-raw-maintenance.md`、`ingestion-index-maintenance.md`
