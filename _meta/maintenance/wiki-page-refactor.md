# wiki-page-refactor.md

> **类别**：maintenance/（维护流程·操作性）
> **职责**：入库查重 + 页面拆分/合并 + MOC 拆分
> **版本**：v1.0 | 2026-06-26

---

## 1. 入库查重（新建前必查）

新建知识页**之前**强制四维查重（"被动变主动"）：

| 维度 | 说明 |
|---|---|
| 标题/aliases | 精确 + 模糊匹配 |
| 向量语义 | knowledge_vectors 相似度 |
| domain+type | 同域同类聚集 |
| 关键词 | 正文关键词重叠 |

- 确认重复 → 转合并流程
- 拆分子页查重：**排除被拆分原页 kb_id**，避免误判

## 2. 页面拆分（>1500 字 / 多知识点）

子页继承 source_refs/originality/created，分配新 kb_id，走查重，原页归档（reason=split）。

## 3. 页面合并（<300 字 / 查重命中）

- source_refs/aliases/tags/血缘取并集
- originality 取最高（original>derivative>reposted）
- verification_status：任一 disputed→disputed
- created 取最早，保留主页面，其余归档（reason=merge）
- 合并不需查重（本身即去重）

## 4. MOC 拆分（达 50 链接）

单 MOC 达 50 链接 → 触发父子拆分检查（见 navigation-maintenance.md + ../templates/moc-template.md）。

> 拆分/合并是关键决策，需用户确认。

---

## 记忆读写清单

- 读：knowledge向量（查重，排除原页 kb_id）、YAML
- 写：knowledge向量（新页）、archive元数据向量（原页归档）、YAML、log_entries
- Harness 管控点：拆分子页查重必须排除被拆原页；合并不查重（本身即去重）
