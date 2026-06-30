# raw-maintenance.md

> **类别**：maintenance/（维护流程·操作性）
> **职责**：inbox→sources 清洗流程 + inbox 滞留提示
> **版本**：v1.0 | 2026-06-26

---

## 1. 清洗入库流程（inbox→sources）

**两步分离**（>10 文件必用预置工具，不要逐文件手动处理）：

```
第一步：批量转换（ingest_inbox.py，秒级）
  python scripts/ingest_inbox.py 00-inbox --sources-dir 01-sources --db _meta/logs.db
  → 扫描 inbox 所有文件，按格式路由转换，写入 01-sources + pending_raw

第二步：批量向量化（kb.py batch-ingest，~15分钟/200文件）
  python scripts/kb.py batch-ingest 01-sources
  → 一次进程攒批 embedding + 批量 upsert
```

单文件或调试时可用：`ingest-source`（逐文件向量化）。

完整流程：
```
检测格式/类型 → 路由 source_type → 格式转换（ingest_inbox.py）
→ 提取元数据 → 元数据校验 → 重命名
→ 写入 sources → 生成向量（batch-ingest）→ 写 tags_vectors
→ 记日志 → 更新 pending_raw → 清理 inbox（移除已处理文件 + 删除随之变空的子目录，保留 inbox 根）
```

### 1.1 格式路由

ingest_inbox.py 内置转换（无外部依赖）：
| 格式 | 转换方式 |
|---|---|
| .md / .zh.md | 剥离旧 frontmatter + SVG 噪音 → 生成新 frontmatter（raw- id）|
| .ipynb | JSON 解析 → 提取 markdown/code cells（跳过 outputs）→ 生成 .md |

外部工具路由（预留接口，未实现则报告"需安装"）：
| 格式 | 对应工具 |
|---|---|
| PDF | pdf_extract.py |
| Word/Excel/PPT | office_extract.py |
| 图片 | ocr_extract.py（NPU OCR）|
| 音视频 | asr_extract.py |

## 3. 元数据提取与校验

按 raw-rules.md 提取 6 字段，校验必填（source_type/collected/originality）。

## 4. 命名规范

`<YYYY-MM-DD>_<source_type>_<标题>.md`，置于 `01-sources/<source_type>/<YYYY-MM>/`

## 5. inbox 清理与滞留提示

- **文件清理**：文件清洗入库（移入 sources）后，移除 inbox 中的原文件。inbox 附件不受保护。
- **空目录清理**：文件移走后，**递归删除因此变空的子目录**，使 inbox 处理后回归整洁。
  - **边界1**：仅删除**空目录**；若子目录内仍有**未处理/清洗失败**的文件，该目录保留，不可删。
  - **边界2**：**保留 inbox 根目录本身**（`00-inbox/`），只清理其下的空子目录。
- **滞留提示**：inbox 文件滞留 7 天未处理 → 巡检提示用户。

## 5.1 批量清洗性能规范（>10 文件必读）

批量上百文件时，**禁止逐文件调用 `kb.py ingest-source`**（每次重载模型，百文件约 25 分钟）。
改用批处理：先批量写好 sources 的 md 文件（经授权门），再一次性向量化：

```
kb.py batch-ingest <01-sources子目录> [--resume] [--force] [--batch-size 64]
```

- 一次进程加载模型、攒批 embed，实测 100 文件 ≈ 2 分钟
- **增量检测（默认）**：基于 manifest 的 mtime+hash 检测，只处理新增+变更文件；改 YAML 不触发重建
- **`--force`**：强制全量重建（模型升级时用）
- `--resume`：中途失败可续跑，跳过已成功的 kb_id
- 自动补全 collected/language（无需 LLM 逐个判断）
- 需 LLM 判断的字段（source_type/originality）应**批量判断**，不逐文件经手
- 详见 ../../planning/实施文档/批量处理性能复盘与优化方案.md

## 6. 外部来源

imported_note 遵循"只引用不复制"，记录 source_url。

> 多语言处理见 `multilingual-raw-maintenance.md`。

---

## 记忆读写清单

- 读：pending_raw（当前待提纯清单状态）
- 写：sources向量（`kb.py batch-ingest`）、pending_raw 初始记录（`ingest_inbox.py`）、log_entries（kb.py 自动写）
- Harness 管控点：清洗后必须写 pending_raw + log_entries，不能只写文件不写记忆；pending_raw 状态流转走 `kb.py pending`，不直接写 SQL
