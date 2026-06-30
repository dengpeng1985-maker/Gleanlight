# source-types.md

> **类别**：rules/（核心规则·声明性）
> **职责**：10 种 source_type 定义与判断标准
> **版本**：v1.0 | 2026-06-26

---

## source_type 枚举（10 种）

| source_type | 含义 | 典型来源 | originality 倾向 |
|---|---|---|---|
| `article` | 文章/博客/资讯正文 | 网页、公众号 | reposted/derivative |
| `book_excerpt` | 书籍摘录/读书笔记 | PDF、电子书 | derivative |
| `practice_log` | 个人实践记录/经验 | 自己写 | original |
| `dialogue` | 对话/访谈/问答记录 | 聊天、会议 | original/derivative |
| `reference` | 参考资料/规范/文档 | API 文档、标准 | reposted |
| `media_transcript` | 音视频/图片转写 | 视频(video)、音频(audio)、图片OCR(image) | derivative |
| `imported_note` | 外部笔记导入 | 飞书、Notion | reposted/derivative |
| `course` | 课程/培训材料 | 课件、讲义 | derivative |
| `research` | 研究/报告/数据 | 研报、论文 | derivative |
| `competitor` | 竞品/对标信息 | 竞品资料 | derivative |

## 判断标准

- 按**内容语义**而非文件格式判断（一个 PDF 可能是 book_excerpt 也可能是 research）
- media_transcript 按媒体类型选子目录：video/ audio/ image/
- 外部来源（imported_note）遵循"只引用不复制"，记录 source_url

## 目录映射

每个 source_type 对应 `01-sources/<source_type>/<YYYY-MM>/` 子目录。

## 与 raw-rules 的关系

raw-rules.md 引用本文件的 source_type 枚举；本文件专管类型定义，便于类型演进时独立维护。
