# wiki-page-lifecycle.md

> **类别**：maintenance/（维护流程·操作性）
> **职责**：知识页状态流转 + 提纯定稿 + 归档 + 恢复
> **版本**：v1.0 | 2026-06-26

---

## 1. 状态流转

```
draft ──定稿4条件──→ active ──到期/废弃──→ deprecated ──→ archived
  ↑                                                          │
  └──────────────── 恢复（archive→draft）───────────────────┘
```

4 状态：draft / active / deprecated / archived

## 2. 定稿 6 条件（draft→active）

1. 必填字段完整（11 血缘字段 + summary）
2. 有来源（source_refs 非空，raw-/output- 前缀均可）
3. required + mandatory 分节齐全（见 writing-rules.md）
4. 通过查重（见 wiki-page-refactor.md）
5. 正文主体为中文（英文专有概念可保留原词并附中文说明，代码/命令保留原文）
6. 血缘有效：有关联的知识页 upstream + depends_on 不应同时为空（纯一手案例/原始概念可例外，见 lineage-rules.md §2.1）

> 定稿是关键决策，需用户确认 + 写授权。

### 2.1 提纯前置：ID 检查 + 检索已有知识（两级检索）⭐

> **背景**：实测发现多批知识生成时"各自孤岛"——第二批不知道第一批已有哪些知识点，
> 导致跨批/跨领域关联缺失，知识图谱断裂为互不相连的孤岛。
> 同时实测发现"每页都 search"在大批量提纯时耗时过高（95页=95次检索），需优化。

**第 0 步：kb_id 冲突检查（每批次开始时执行 1 次）**

0. 执行 `kb.py check-ids`（零 token，Python 扫描文件系统），获取：
   - 已用 ID 列表 + 重复 ID + 缺号
   - 按前缀分组的下一个可用 ID（如 `RR-038`）
1. 据此为本批知识页分配 ID，**禁止凭记忆分配**（会导致撞号冲突）

**两级检索流程**：

**第一级：主题域预检索（每批次开始时执行 1 次）**

1. 用该主题域的 3-5 个核心概念各执行 `kb.py search "<概念>" --topk 10`
2. 汇总检索结果，生成**已有知识关联地图**（共享给本批所有子代理）
3. 关联地图格式：`{已有kb_id: {title, domain, summary}}`，子代理可据此判断跨领域关联

**第二级：每页按需补充检索（子代理判断是否需要）**

4. 子代理生成知识页时，先查关联地图判断是否有 upstream/depends_on/related
5. **如果该页有独特概念不在关联地图覆盖范围内**，补充执行 1 次 `kb.py search "<独特概念>" --topk 10`
6. 如果该页概念已在关联地图中充分覆盖，**可跳过逐页 search**

> ⚠️ **禁止"闭门生成"**——不检索已有知识就提纯，会导致跨批关联缺失。
> 两级检索是效率优化，不是取消检索。主题域预检索 + 按需补充 = 既有覆盖面又有效率。
> 检索次数从 N页×1次 → 1批×5次 + 少量补充 ≈ 减少 60-70%。

### 2.2 写盘前血缘校验清单（每页写盘前必检）⭐

> **背景**：实测发现 AI 倾向把所有关联一律塞进 `related`，导致 upstream/depends_on 系统性为空、知识网络退化为"只有弱关联"的扁平结构。
> 此清单是**写盘前的强制闸门**，在文件写入磁盘前逐项检查，不通过不得写盘（见 lineage-rules.md §2.1）。

**每页写盘前，必须逐项检查**：

| # | 检查项 | 不通过则 |
|---|---|---|
| 1 | 本页有任何关联（related 非空）时，upstream + depends_on 是否至少有一个非空？ | 按 lineage-rules.md §2.1 强制判定步骤重新分类 |
| 2 | upstream/depends_on 填的是 kb_id（如 `kb-20260628-120004`），不含下划线和标题？ | 改为纯 kb_id |
| 3 | upstream/depends_on 每条关联，正文是否有对应的 `[[文件名\|标题]]` 双链 + 一句关联理由？ | 补双链和理由 |
| 4 | related 里是否混入了本应是 upstream/depends_on 的知识？（自问：它是推导来源吗？是前提依赖吗？） | 移到对应字段 |
| 5 | 双链目标文件是否真实存在？ | 修正文件名或删除悬空链接 |

> ⚠️ **第 1 项是核心**：若 related 非空但 upstream + depends_on 全空，**必须**按 lineage-rules.md §2.1 逐条自问重新分类，不得默认全留 related。
> 纯一手案例/原始概念确实无推导来源与前提依赖时可例外，但需在正文说明。

## 3. 废弃→归档（deprecated→archived）

- valid_until 过期 / 被取代 / 修剪判据命中
- 归档动作：status=archived + 追加归档4字段 + 移到 03-archive/<domain>/ + 删正文向量保留元数据向量

## 4. 修剪四判据（7.4）

无检索命中（90天）+ 低质量 + 无血缘关联 + 长期未更新 → 修剪候选（用户确认）

## 5. 恢复（archive→knowledge）

移回原路径 → 清除归档4字段 → status=draft → maturity 推导 → 重建正文向量

## 6. 冲突降级

检测到冲突 → conflict_status 标记 → 严重时 status 降 draft（见 conflict-resolution.md）

## 7. 向量维护策略

基于 `_meta/file_manifest.json` 文件指纹清单做增量检测，避免全量重建：

| 场景 | 命令 | 说明 |
|---|---|---|
| 新增知识页 | `batch-index <目录>` | 增量检测自动发现新文件并索引 |
| 修正正文内容 | `batch-index <目录>` | 检测到 body hash 变化，自动重建该文件向量 |
| 改 YAML 关联字段 | 无需操作 | hash 只算正文 body，改 upstream/related 不触发重建 |
| 删除知识页 | `cleanup-vectors --collection knowledge_vectors` | 清理文件已删除但向量残留的 kb_id |
| 模型升级/chunk 策略变更 | `batch-index <目录> --force` | 强制全量重建（忽略 manifest）|

- **两级检测**：mtime 快筛（微秒级）→ hash 确认（只对 mtime 变了的文件算）
- **首次运行**：manifest 为空，所有文件判为新文件，等价于全量重建
- **--resume**：和增量检测可共存，先增量筛选再排除 log_entries 已成功的

---

## 记忆读写清单

- 读：pending_raw、sources向量、knowledge向量（查重）、YAML
- 写：YAML状态字段、knowledge向量、pending_raw（`kb.py pending` 标记已提纯）、log_entries（kb.py 自动写）
  - 归档时：archive元数据向量、删 knowledge 正文向量
  - 恢复时：重建 knowledge向量、清归档字段
- Harness 管控点：提纯必须先读 knowledge向量查重，不能跳过；执行层必须经 `kb.py pending` 更新状态 + `kb.py index` 写向量（不直接写 SQL）
