# 知识页模板（wiki-page-template）

> 使用说明：
> - 复制本模板创建新 Wiki 页面，将 `{{字段}}` 替换为实际值
> - 根据 `type` 选择对应分节约定（见下方分节骨架）
> - YAML frontmatter 必须完整填写；required + mandatory 分节必须齐全
> - 类别/状态/成熟度取值见各字段注释

---

## YAML Frontmatter 模板

```yaml
---
id: "kb-{{YYYYMMDD}}-{{HHMMSS}}"                  # 稳定标识
title: "{{标题}}"                                  # 页面标题（与正文 H1 一致，向量 metadata 依赖此字段，必填）
type: "{{type}}"                                  # concept/method/model/case/issue/claim/entity/tool
domain: "{{domain}}"                              # 中文领域名（开放集合）
status: "draft"                                   # draft/active/deprecated/archived
maturity: "seedling"                              # seedling/growing/evergreen/decay
created: "{{YYYY-MM-DDTHH:MM:SS+08:00}}"
updated: "{{YYYY-MM-DDTHH:MM:SS+08:00}}"
aliases:                                          # 2-5 个别名（检索消歧，标题与常见叫法不一致时强制；简单页可空）
  - "{{别名1}}"
source_refs:                                      # 非空，填 raw-id（如 raw-20260622-001），不填文件名
  - "raw-{{YYYYMMDD}}-{{序号}}"
upstream: []                                      # 上游 kb_id（如 kb-20260628-200001），不填文件名；写时需在正文给关联理由
depends_on: []                                    # 强依赖 kb_id（如 kb-20260628-200001），不填文件名；写时需在正文给关联理由
related: []                                       # 弱关联 kb_id（如 kb-20260628-200001），不填文件名
tags:                                             # 3-7 个横向主题标签（简单页可空）
  - "{{标签1}}"
valid_until: null                                 # YYYY-MM-DD / null / unknown
verification_status: "pending"                    # pending/verified/disputed
conflict_status: "none"                           # none/detected/reviewing/resolved
quality:                                          # 0-100 整数（按 quality-rules.md 计算）
  completeness: 0
  confidence: 0
  freshness: 0
originality: "derivative"                         # original/derivative/reposted（继承自来源）
summary: "{{50-150字摘要，含2-3个查询关键词，不含换行}}"
---
```

---

## 分节骨架（按 type）

> 标记：【必填】required · 【强制】mandatory（缺失扣分）· 【推荐】recommended
> 类比/举例对 7 类强制（issue 除外）。

### concept（概念）
- 【必填】定义
- 【强制】类比/举例
- 【推荐】适用场景 / 关联概念 / 常见误区

### method（方法）
- 【必填】步骤概述
- 【强制】操作步骤 / 类比举例
- 【推荐】前置条件 / 参数说明 / 常见错误 / 关联方法

### model（模型）
- 【必填】模型概述
- 【强制】核心要素 / 关系说明 / 类比举例
- 【推荐】适用场景 / 局限性 / 演进版本

### case（案例）
- 【必填】案例背景
- 【强制】关键决策 / 类比举例
- 【推荐】实施过程 / 结果与影响 / 可复用经验

### issue（问题）
- 【必填】问题描述
- 【强制】根因分析
- 【推荐】解决方案 / 预防措施 / 相关 issue

### claim（主张）
- 【必填】核心主张
- 【强制】支持论据 / 类比举例
- 【推荐】反方观点 / 适用边界 / 置信度评估

### entity（实体）
- 【必填】定义
- 【强制】关键属性 / 类比举例
- 【推荐】相关实体 / 应用场景 / 变体版本

### tool（工具）
- 【必填】功能概述
- 【强制】核心功能 / 类比举例
- 【推荐】使用场景 / 配置要点 / 竞品对比 / 相关工具

---

## 正文末尾（来源与关联）

> **双链格式铁律（Obsidian 图谱兼容）**：所有 `[[...]]` 必须指向**真实存在的完整文件名（不含 .md）**，
> 推荐用 `[[完整文件名|可读标题]]` 形式（`|` 后为显示文字）。
> 知识页文件名约定：`<kb-id>_<标题>.md`，故双链写 `[[kb-20260628-200001_向量数据库|向量数据库]]`。
> ❌ 禁止只写 `[[kb-id]]`（id≠文件名，会在图谱产生悬空空心节点）。
> ❌ 禁止双链指向 Raw 文件（Raw 不在图谱中）；引用 Raw 来源用 YAML `source_refs` 填 raw-id，不用正文双链。

```markdown
---
## 来源
- source_refs: raw-20260622-001, raw-20260622-003（YAML 填 raw-id，不用双链）

## 关联理由
- upstream [[kb-20260628-200001_标题|标题]]：<一句话关联理由>
- depends_on [[kb-20260628-200001_标题|标题]]：<一句话关联理由>
- related [[kb-20260628-200001_标题|标题]]：<可选说明>
```

> **关联必须落到正文双链**：YAML 的 `upstream/depends_on/related` 仅是机器索引；
> 要让 Obsidian 图谱/反向链接生效，**必须在正文用 `[[文件名|标题]]` 实际写出对应双链**，
> 不能只填 YAML 数组（否则图谱无连线，知识点呈孤立态）。

---

## AI 填充指南

| 字段 | 来源 |
|---|---|
| id/created/updated | AI 自动生成 |
| type/domain | AI 判定，用户可调 |
| summary/aliases/tags | AI 生成 |
| quality | AI 按 quality-rules.md 计算 |
| status=active | **用户确认定稿**（关键决策）|

> 规则依据：`_meta/rules/writing-rules.md`、`lineage-rules.md`、`quality-rules.md`
