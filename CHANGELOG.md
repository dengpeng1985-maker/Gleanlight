# 变更记录（CHANGELOG）

> 本文件记录"拾光"知识库模板的每次版本变更，倒序排列（最新在前）。
> 各规则/流程文件的内部版本号见各文件头部 `> 版本：` 标注。

---

## v1.3.1 | 2026-07-01（热修复）

本轮聚焦：增量检测性能优化。v1.3 流式批处理解决了"全量攒批内存爆炸"，但 `_detect_changes` 在增量模式下仍对所有文件（含未变更的）先 `parse_md` 拿 id 再查 manifest，导致 200+ 文件全 parse 几百毫秒、且必须读文件内容。

| # | 文件 | 变更 | 背景 |
|---|---|---|---|
| 1 | `kb.py` · `_detect_changes` | 重构检测漏斗：`os.stat`(mtime) 快筛 → mtime 变了才 read_text+hash → hash 变了才进 to_rebuild；manifest 新增 path→(kid,entry) 反向索引；孤儿检测改为 path 集合差集，不再"parse_md 建 current_ids" | 实例项目跑 batch-ingest 时虽然只新增 10 个文件，但旧代码仍对所有 200+ sources 做 parse_md，造成"为什么扫所有文件"的困惑；且对未变文件也 read_text 浪费 IO |
| 2 | `AGENTS.md` | 版本 v1.3 → v1.3.1 | 本轮收口 |

**优化效果**（增量模式，200+ 文件，仅 10 个新增/变更）：

| 项 | v1.3 | v1.3.1 |
|---|---|---|
| 文件读取次数（read_text）| 200+（全部）| ~10（仅变更文件）|
| parse_md 次数（增量检测阶段）| 200+ | 0（检测阶段不 parse，to_process 在 _batch_core 内才 parse）|
| hash 计算次数 | 200+（mtime 变了的）| 仅 mtime 变了的少量 |
| os.stat 次数 | 200+ | 200+（毫秒级，无开销）|
| 增量检测耗时（估）| 3-12 秒 | <1 秒 |

**兼容性**：完全向下兼容旧 manifest（自动建 path 反向索引）；`--force` 行为不变（直接全量处理文件列表）。

---

## v1.3 | 2026-07-01

本轮聚焦：批处理性能与内存、可观测性、巡检加固、GPU/CPU 可见性。

> 背景：实例项目实战中暴露三类工程问题——① 全量攒批导致内存 3.2GB、长时间无输出，用户以为卡死；② OOM 时只能人工调小 batch_size 重试；③ 无法确认 embedding 走了 GPU 还是 CPU，且巡检重复读文件 4 次、metadata 硬编码 limit=1000 大库漏检。本轮系统性加固。

### 一、性能与内存优化

| # | 文件 | 变更 | 背景 |
|---|---|---|---|
| 1 | `kb.py` | 重构 `_batch_core` 为**流式 pipeline**：按 `--pipeline-batch`（默认 256 chunks）分组，embed+upsert+log 完即释放，不再全量攒 all_texts/all_points 5 份副本 | 批处理 4000+ chunks 内存涨到 3.2GB、长时间无输出 |
| 2 | `kb.py` | 批处理**OOM 自动降级**：numpy/onnxruntime 内存失败 → pipeline_batch 自动减半重试（256→128→64→32→16，最多 4 次）；降级时 stderr 打印提示 | 实例项目 batch_size=64 OOM，AI 人工调 16 重试 |
| 3 | `kb.py` | `_embed_store`/`_embed_store_batched` 默认 `batch_size=16`（原 64 易 OOM）| 大 batch 在集显/8GB 机器易 OOM，默认取保守值 |
| 4 | `kb.py` | `cmd_fix_format` reindex 改为**只重建被修改的文件**（不再全量重建目录），并同步更新 manifest | fix-format 改几个文件却全量重索引 N 个文件，时间浪费 |

### 二、可观测性

| # | 文件 | 变更 | 背景 |
|---|---|---|---|
| 1 | `kb_common.py` | `get_models()` 首次初始化时在 stderr 打印实际 provider（DmlExecutionProvider/CPU），DirectML 不可用给出 ⚠ 警告 | 实例项目运行时无法确认 GPU 是否真的起作用 |
| 2 | `kb.py` | 批处理 + `_index_files`/`fix-format` reindex 全部加 stderr 进度输出（每 5 文件打一行含 ok/failed/chunks/elapsed/eta）；stdout 保留纯 JSON；新增 `--quiet` 关闭 | 实例项目 35 分钟无输出，用户以为卡死 |
| 3 | `kb.py` | `batch-index`/`batch-ingest` 新增 `--pipeline-batch <N>` 参数 | 不同内存机器可手动调优 |
| 4 | `kb_common.py` | 新增 `detect_format_violations(text, file_dir)` 轻量检测函数（只检测不构造新文本，比 normalize 快）；audit 改为使用它 | audit 之前调 `normalize_markdown()` 再比较字符串，性能差 |
| 5 | `kb.py` | `cmd_audit` 输出新增 `markdown_format_details`（kb_id → [{rule, line, msg}]），含具体违规规则与行号 | 格式违规只能看到 id，无法定位修复 |

### 三、巡检加固

| # | 文件 | 变更 | 背景 |
|---|---|---|---|
| 1 | `kb.py` | `cmd_audit` 重构为**单遍文件扫描**（消除重复 read_text/parse_md 4 次）| 大库巡检 IO 浪费 3-4 倍 |
| 2 | `kb.py` | metadata 异常检测改为**分页 scroll + chunk_idx=0 filter**，不再硬编码 limit=1000 | >1000 点时漏检 maturity_decay/status_conflict/valid_until_expired |
| 3 | `kb.py` | B6（图片相对路径缺失）检测修复：audit 传入正确 file_dir（之前 file_dir=None 导致 B6 全跳过）| 实例项目图片缺链无法被发现 |
| 4 | `scripts/README.md` | 新增 4.4 节"性能与内存调优"（参数表、进度说明、OOM 降级、provider 可见性、audit 性能）| 用户/AI 不知道如何调参 |
| 5 | `AGENTS.md` | G 节批量命令表更新（默认 batch_size 16、补 `--pipeline-batch`/`--quiet`、说明流式+OOM 降级+进度）| 命令表与新能力同步 |
| 6 | `AGENTS.md` | 版本 v1.2 → v1.3 | 本轮收口 |

### 四、设计原则沉淀

- **流式批处理**：`_batch_core` 改为 N chunks 一组 pipeline 流式处理，内存从"全量级"降到"pipeline-batch 级"，默认 pipeline-batch=256 内存峰值 ~300-500MB。
- **OOM 自动降级**：pipeline-batch 自动减半重试，消除人肉调参。
- **可观测性优先**：stderr 进度 + provider 打印 + audit 详细违规项（markdown_format_details 含具体规则与行号），不再"盲跑"。
- **幂等+单遍原则**：_index_files/_batch_core 逐文件流式 upsert，audit 单遍扫完。

---

## v1.2 | 2026-07-01

本轮聚焦：入库流水线格式合规、inbox 原文件归档、AI 工具复用治理、安全预览门禁。

> 背景：实例项目实践中暴露两类反复问题——① AI 接到任务不先查内置工具就自写一次性脚本；② 外部资料格式不合规（表格上下缺空行导致整表不渲染），且入库时无自动规范化、无事后修复工具。本轮系统性修复。

### 一、规则与流程改进

| # | 文件 | 变更 | 背景 |
|---|---|---|---|
| 1 | `AGENTS.md` | A 节新增第 5 条铁律"工具复用优先（复用 > 扩展 > 自研）"+ 3 条违反红线 | AI 反复自写一次性脚本，绕过内置工具 |
| 2 | `AGENTS.md` | B 节执行模型新增 **②.5 工具复用扫描**步骤 + 强制产出物清单（列已扫描工具/最相关工具/复用判断）| 铁律 5 需可执行、可核查 |
| 3 | `AGENTS.md` | G 节命令表：inbox 转换行补 `--move-processed-to`；新增"格式合规修复"`fix-format` 行；`audit` 检出项补 `markdown_format_violation`/`manifest_hash_drift` | 命令表与新增能力同步 |
| 4 | `AGENTS.md` | 版本 v1.1 → v1.2 | 本轮收口 |

### 二、代码与脚本改进

| # | 文件 | 变更 | 背景 |
|---|---|---|---|
| 1 | `kb_common.py` | 新增 `normalize_markdown(text, level, file_dir)` 共享函数：A 全档（A1~A10 空行/换行规范 + HR 前后空行）+ B1/B3（HTML 残留剥离、分隔符规范）+ B5/B6（YAML/图片只报告）；三档级别 minimal/standard/aggressive；**代码围栏内容保护 + 幂等 + 不动 frontmatter** | 外部资料格式不合规（GFM 表格缺空行等），入库无自动规范化 |
| 2 | `ingest_inbox.py` | 转换路径（.md/.zh.md/.ipynb）接入 `normalize_markdown(level=standard)`；缺依赖时优雅降级不阻断；报告加 `normalize_violations_total`/`normalize_available` | 入口预防：新入库 Raw 自动合规 |
| 3 | `ingest_inbox.py` | 新增 `--move-processed-to`/`--move-failed-to`：转换成功/失败的 inbox 原文件按 `<YYYY-MM>/` 归档（移动非删除、只移成功项、同名防覆盖）| inbox 原文件转换后无归档机制，越积越多 |
| 4 | `kb.py` | 新增 `fix-format` 子命令：批量格式修复。**默认预览态（不改文件）**，输出改动行数 + 前 3 个 diff 片段 + hint；加 `--apply` 才写盘并默认自动重建向量；`--dry-run` 兼容别名；`--no-reindex`/`--target` | 存量文件缺批量修复工具；防止误批量改（先看后改）|
| 5 | `kb.py` | `cmd_audit` 新增两检测项：`markdown_format_violation`（跑 normalize 有差异即列入）、`manifest_hash_drift`（文件 body hash ≠ manifest 记录，即"改了文件但未重建向量"）| 巡检发现 + 兜底"改了没重建"场景 |

### 三、文档

| # | 文件 | 变更 |
|---|---|---|
| 1 | `scripts/README.md` | 4.1 命令表补 `fix-format`/`audit` 检出项；4.2 补 inbox 原文件处理（`--move-*`）与 normalize 集成说明；新增 **4.3 节** normalize_markdown 三档规则详解 + fix-format 两步走（预览→--apply）+ 推荐流程 |
| 2 | `CHANGELOG.md` | 新增本条目 |

### 四、设计原则沉淀

- **三层防线**：入口预防（ingest 自动 normalize）→ 巡检发现（audit 双检测项）→ 修复工具（fix-format），共享同一套 `normalize_markdown` 规则（单点定义、三处复用）。
- **不靠人记**：fix-format 默认预览 + `--apply` 才执行、修改后默认自动重建向量、`manifest_hash_drift` 巡检兜底——把"记得先 dry-run / 记得重建向量"的人工负担降为工具默认行为。

---

## v1.1 | 2026-06-30

本轮聚焦：规则漏洞修复、工程质量提升、性能优化、品牌定位。

### 一、规则与流程改进

| # | 文件 | 变更 | 背景 |
|---|---|---|---|
| 1 | `wiki-page-lifecycle.md` | 定稿条件 4→6 条：新增第 5 条"正文主体为中文"、第 6 条"血缘有效" | 知识页语言无硬性约束；related_only 问题反复发生 |
| 2 | `wiki-page-lifecycle.md` | §2.1 新增"第 0 步：kb_id 冲突检查"，强制提纯前跑 `kb.py check-ids` | ID 撞号导致 37 篇冲突 |
| 3 | `wiki-page-lifecycle.md` | 新增 §2.2 写盘前血缘校验清单（5 项，不通过不得写盘）| AI 默认全填 related，upstream/depends_on 系统性为空 |
| 4 | `writing-rules.md` | §1 表达要素表新增"语言 \| 强制 \| 正文主体为中文"行 | 知识页语言要求从惯例升级为规则 |
| 5 | `multilingual-raw-maintenance.md` | 新增 §4 Raw→Knowledge 语言转换规则 | 英文 raw 提纯缺乏语言转换指引 |
| 6 | `outputs-maintenance.md` | 新增 §1.1 生成检查清单（7 项写盘前必检）| outputs 产出物不合规（字段缺失/命名错误/链接格式错）|
| 7 | `output-report-template.md` | 顶部新增 ⛔"生成前必读"强制声明（3 项硬性要求）v1.0→v1.1 | 模板不够强制，AI 自创 frontmatter |
| 8 | `lineage-rules.md` | 引用强化（被 wiki-page-lifecycle §2.2 / §2 定稿第 6 条引用）| 提纯时未加载血缘规则是 related_only 根因 |
| 9 | `search-rules.md` | `BGE-M3 dense + sparse` → `intfloat/multilingual-e5-large dense + Qdrant/bm25 sparse` | 规则与实际代码不一致 |
| 10 | `multilingual-raw-maintenance.md` | `BGE-M3 多语言能力` → `multilingual-e5-large 多语言能力` | 同上 |
| 11 | `AGENTS.md` | C 表"提纯知识"加载规则补上 `rules/lineage-rules.md` | 提纯时未加载血缘规则 |
| 12 | `AGENTS.md` | C 表"生成报告"加载规则补上 `templates/output-report-template.md` | 生成 outputs 时未加载模板 |
| 13 | `AGENTS.md` | 命令表新增"提纯-ID检查"行（提纯前强制，只读）| ID 冲突无前置检查 |
| 14 | `AGENTS.md` | 新增 ⚠️ 提纯语言要求提示 | 语言规则需入口可见 |
| 15 | `AGENTS.md` | 新增 ⚠️ outputs 生成要求提示 | outputs 规范需入口可见 |
| 16 | `01-路径分区与文件授权.md` | 实践案例保护目录更新为真实结构（00-inbox/01-sources/02-knowledge/03-archive/04-outputs/_meta）| 旧目录清单过时 |
| 17 | `01-路径分区与文件授权.md` | 实践案例路径 `产品知识库` → `知识库`（6 处）| 路径名过时 |
| 18 | `规划方案.md` / `内容规范.md` / `R6-E-05` / `AGENTS.md`（项目根）| 实践案例路径 `产品知识库` → `知识库` | 同上（planning 目录未改）|

### 二、代码与脚本改进

| # | 文件 | 变更 | 背景 |
|---|---|---|---|
| 1 | `kb.py` | 新增 `cmd_check_ids` 子命令：扫描 kb_id 冲突/缺口/下一个可用 ID（零 token）| ID 分配无冲突检查机制 |
| 2 | `kb.py` | `cmd_audit` 新增入向关联索引 + `root_source` 分类：修正 isolated 误判（被依赖的根节点不再判为孤岛）| audit 只看出向，根节点被误判为孤立 |
| 3 | `ingest_inbox.py` | `extract_type_from_filename` 先去扩展名再 split | source_type 带上 .md 后缀导致创建带 .md 的目录名 |
| 4 | `ingest_inbox.py` | 主流程末尾新增第 4 步空目录清理（`os.walk` bottom-up + `rmdir`）| inbox 转换后残留空目录壳 |
| 5 | `kb_common.py` | SQLite journal_mode 回退为 WAL（DELETE 模式下 journal 因句柄竞争频繁进回收站）| DELETE 模式比 WAL 更容易产生回收站文件 |
| 6 | `kb_common.py` | 新增 `_auto_providers()` 函数：运行时检测可用 provider，DirectML 优先、CPU 兜底 | 硬编码 DmlExecutionProvider 在无 GPU 环境报错 |
| 7 | `requirements.txt` | `onnxruntime` → `onnxruntime-directml`（Intel Arc 核显 GPU 加速，推理速度 2-3x）| CPU 推理慢 |
| 8 | `setup.ps1` | 新增第 7 步模型预热（setup 时下载 embedding 模型，首次 ingest 不再等待）| 首次建向量时模型下载等待过长 |
| 9 | `setup.ps1` | 第 2 步从"直接删除 .venv"改为"重命名为 .venv.bak"（安全回退）| 升级失败时无法恢复 |

### 三、文档与品牌

| # | 文件 | 变更 |
|---|---|---|
| 1 | `README.md` | 新增产品介绍：品牌名"拾光"、LLM WIKI 架构理念、AI Agent 驱动、适用场景、架构理念三层模型、知识生命周期 |
| 2 | `CHANGELOG.md` | 新增本文件 |



---

## v1.0 | 2026-06-26

初始版本。知识库模板首次成型，包含：

- 完整目录结构（00-inbox / 01-sources / 02-knowledge / 03-archive / 04-outputs / _meta / .qdrant）
- 规则体系（rules/ 12 个文件）：路径分区、文档层级、血缘、写作、检索、单一职责等
- 维护流程（maintenance/ 13 个文件）：生命周期、回流、巡检、归档、冲突解决等
- 模板（templates/ 3 个）：知识页、MOC、outputs 报告
- 脚本（scripts/）：kb.py（向量索引）、ingest_inbox.py（inbox 转换）、setup.ps1（环境初始化）、init 脚本
- AGENTS.md（AI 操作入口）、README.md（说明文档）

---

*文档结束*
