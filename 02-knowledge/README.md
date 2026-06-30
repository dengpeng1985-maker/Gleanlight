# 02-knowledge · 正式知识层（S1 当前理解）

> 数据流向：inbox(00) → sources(01) → **knowledge(02)** → archive(03) / outputs(04)

## 职责

- 知识库核心：Wiki 知识点（active 主体），AI 基于 Raw 编译、用户确认定稿
- 按 domain 分子目录组织
- 内含全局导航 `INDEX.md` + 各领域 `<domain> MOC.md`

## 结构

```
02-knowledge/
  ├── INDEX.md                  ← 全局导航（第一道入口）
  ├── 知识管理/
  │   ├── 知识管理 MOC.md         ← 领域导航（父 MOC）
  │   └── kb-YYYYMMDD-HHMMSS_标题.md
  └── <其他domain>/...
```

> domain 过多/单 MOC 超 50 链接时，可拆父子 MOC（见 `../_meta/maintenance/navigation-maintenance.md`），子目录不改变 domain。

## 知识页规范

- 8 种 type：concept / method / model / case / issue / claim / entity / tool
- 4 种 status：draft / active / deprecated / archived
- 4 种 maturity：seedling / growing / evergreen / decay
- 血缘：11 必填 + 3 推荐 + maturity + valid_until + 冲突状态
- 大小：300-1500 字

## 对应规则

- 模板：`../_meta/templates/wiki-page-template.md`
- 规则：`../_meta/rules/`（lineage/quality/writing/single-responsibility...）
