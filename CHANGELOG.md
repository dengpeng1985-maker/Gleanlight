# 变更记录（CHANGELOG）

> 本文件记录"拾光"知识库模板的每次版本变更，倒序排列（最新在前）。
> 各规则/流程文件的内部版本号见各文件头部 `> 版本：` 标注。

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

### 四、保留未改（有意为之）

| 文件 | 原因 |
|---|---|
| `规划方案.md:51`"产品知识库（特定领域）" | 概念描述，非路径引用 |
| `plans/01-规划方案.md:41` | 历史进度记录，按规则不删改历史 |
| `planning/` 目录全部 | 用户要求 planning 文档不做变更 |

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
