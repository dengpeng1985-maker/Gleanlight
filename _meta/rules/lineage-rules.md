# lineage-rules.md

> **类别**：rules/（核心规则·声明性）
> **职责**：知识血缘字段规范 + 关联理由强制级别 + source_refs 前缀
> **版本**：v1.0 | 2026-06-26

---

## 1. 血缘字段（11 必填 + 3 推荐 + 2 扩展）

**必填（11）**：`id` / `type` / `domain` / `status` / `created` / `updated` / `aliases` / `source_refs` / `upstream` / `depends_on` / `related` / `tags`

**推荐（3，服务质量度量）**：`confidence` / `verification_status` / `conflict_status`

**扩展（服务生长/时效）**：`maturity` / `valid_until`

## 2. 关系类型判断

```
Raw 证据来源      → source_refs
知识推导来源      → upstream
成立前提或强依赖  → depends_on
弱关联或参考关系  → related
```

### 2.1 关系类型强制判定步骤（生成/提纯时逐条执行）⭐

> **背景**：实测发现 AI 倾向把所有关联一律塞进 `related`，导致 upstream/depends_on 系统性为空、
> 知识网络退化为"只有弱关联"的扁平结构。以下为**强制纠偏规则**。

**每发现一条关联知识页，必须按顺序自问，命中即归入对应字段，不得跳过**：

1. **它是本页的推导/演化来源吗？**（本页观点/方法是从它发展、提炼、推进而来）
   → 是 → `upstream`（并在正文写关联理由）
2. **不理解它就无法理解本页吗？**（它是本页成立的前提概念/强依赖）
   → 是 → `depends_on`（并在正文写关联理由）
3. **只是同主题、可参考、互补，但无推导/依赖关系？**
   → 是 → `related`

**反模式（禁止）**：
- ❌ 默认全填 `related`、把 upstream/depends_on 留空图省事
- ❌ 用 `related` 规避"upstream/depends_on 必须写关联理由"的硬要求
- ⚠️ 一篇知识若有任何关联，**upstream + depends_on 通常不应同时为空**（纯一手案例/原始概念可例外，但需确实无推导来源与前提依赖）

**类型经验提示**（非硬性，辅助判断）：
- `method`/`model`：常 `depends_on` 其前提概念（concept），常 `upstream` 其所改进的旧方法
- `claim`：常 `upstream` 支撑它的证据型知识
- `concept` 派生概念：常 `upstream` 母概念
- `case`：常 `depends_on` 它所应用的方法/概念；`upstream` 可空（一手实践）

## 3. 关联理由强制级别

| 关系类型 | 关联理由 |
|---|---|
| `upstream` | **必须**在正文写一句关联理由 |
| `depends_on` | **必须**在正文写一句关联理由 |
| `related` | 推荐写，不强制 |
| 正文普通双链 | 不强制 |

> 关联理由写在双链旁，一句话即可。

## 3.1 双链格式规范（Obsidian 图谱兼容）⭐

> 所有正文 `[[...]]` 双链**必须指向真实存在的完整文件名（不含 .md）**，推荐 `[[完整文件名|可读标题]]`。

- **文件名约定**：知识页 = `<kb-id>_<标题>.md`，MOC = `<领域名> MOC.md`，Raw = `raw-xxx_标题.md`
- **正确**：`[[kb-20260628-200001_向量数据库|向量数据库]]`
- **错误**：`[[kb-20260628-200001]]`（id≠文件名 → 图谱悬空空心节点 → 误点生成空文档）
- **YAML ≠ 图谱**：`upstream/depends_on/related` 列表填 **kb_id**（如 `kb-20260628-200001`）供机器索引；但**必须同时在正文用 `[[文件名|标题]]` 写出双链**，否则 Obsidian 图谱/反向链接无连线，知识点呈孤立态

**YAML 关联字段格式（v1.4 强化）⭐**：

| 字段 | ✅ 正确（填 kb_id）| ❌ 错误（填文件名）|
|---|---|---|
| `upstream` | `kb-20260628-200001` | `kb-20260628-200001_向量数据库` |
| `depends_on` | `kb-20260628-200001` | `kb-20260628-200001_向量数据库` |
| `related` | `kb-20260628-200001` | `kb-20260628-200001_向量数据库` |

> ⚠️ YAML 关联字段**只填 kb_id（`kb-YYYYMMDD-序号`），不含下划线和标题**。
> 填文件名会导致 `kb.py audit` 判悬空、机器索引断裂。正文双链才用文件名。

- **悬空校验**：双链目标文件必须真实存在（见 navigation-maintenance.md 悬空检测 / `kb.py linkcheck`）
- **双链范围约束**：正文 `[[...]]` 双链**只指向 02-knowledge 下的知识页和 MOC**，**不指向 01-sources 的 Raw 文件**（Raw 不在图谱中，指向它会变成悬空空心节点）。引用 Raw 来源用 YAML `source_refs`，不用正文双链。

## 4. source_refs 规范（v1.3 修订）

> **v1.3 变更**：Raw 的 id 前缀统一为 `raw-`（见 raw-rules.md §2.1），
> source_refs 引用 Raw 时填 Raw 的 `raw-` id，并**按 frontmatter id 匹配校验**（不按文件名）。

| 来源类型 | source_refs 填的值 | 校验方式 |
|---|---|---|
| Raw 原始素材 | `raw-<YYYYMMDD>-<序号>`（如 `raw-20260622-301`）| 在 01-sources 下遍历 Raw frontmatter 的 `id` 字段匹配 |
| 回流的 outputs | `output-<YYYYMMDDTHHMMSS>-<slug>` | 在 04-outputs/ 目录存在对应文件 |

- 允许多个 source_refs（多来源整合，可混合两种类型）
- **定稿校验（draft→active 时强制）**：source_refs **必须非空**——无来源的知识页不可定稿。`kb.py audit` 的 `lineage_issues.no_source_refs` 会检出违规页。
- **禁止引用不存在的 Raw id**（frontmatter 匹配不到即判"悬空"）
- **校验规则**：source_refs 的值必须能在对应来源（01-sources 的 frontmatter id / 04-outputs 的文件）中匹配到；**不依赖文件名、不依赖前缀模式**（按 id 值匹配）

> ⚠️ **存量数据注意**：若存量 Raw 的 id 用了 `kb-` 前缀（历史遗留），
> 迁移为 `raw-` 前缀前，校验脚本应兼容"按 frontmatter id 值匹配"逻辑，避免误报悬空。
> 迁移方法见 planning/实施文档/相应迁移方案。

## 5. 跨领域关系

- `related_domains`：领域层级/相关关系
- 双链 `[[文件名|标题]]`：正文引用关系（指向真实文件名，见 3.1）
- MOC：领域内导航聚合
