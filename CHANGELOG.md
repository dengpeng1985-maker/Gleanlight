# 变更记录（CHANGELOG）

> 本文件记录"拾光"知识库模板的每次版本变更，倒序排列（最新在前）。
> 各规则/流程文件的内部版本号见各文件头部 `> 版本：` 标注。

---

## v1.4.3 | 2026-07-09

本轮聚焦：修复 finalize-check 三大设计缺陷——字段列表混入Raw字段、type体系过时、分节要求与writing-rules脱节；同步补全模板title字段。

### 一、问题定位（38篇新文件提交定稿审核时暴露）

批量 finalize-check 发现3类报错：
1. **"缺字段 language/collected"**：这两个是 Raw(01-sources) 页字段，知识页不需要——脚本错误混入
2. **"未知 type method/tool/entity/model"**：writing-rules.md §2 正式定义了8种type（concept/method/model/case/issue/claim/entity/tool），但脚本 FINALIZE_SECTION_REQ 只有7种旧版type（concept/howto/principle/case/pitfall/moc/source），两边完全脱节
3. **"必填分节缺失: 核心"**：脚本中 concept required 是 `["定义","核心"]`，但 writing-rules 中 concept required 只有 `["定义"]`，mandatory是 `["类比/举例"]`；"核心"是旧版分节名

经采样存量50篇 active 页验证：language/collected 0%出现，confidence(顶层)0%出现（confidence在quality子对象里）；title/aliases/quality/originality/verification_status/updated 98-100%出现。

### 二、修复内容

**`scripts/kb_utils.py`：**
- FINALIZE_REQUIRED_FIELDS：移除 language/collected/confidence(顶层)；新增 title/updated/aliases/tags/verification_status/quality/originality（与存量页实际字段对齐）
- FINALIZE_NULLABLE_FIELDS：新增 aliases/tags/verification_status 允许空值
- FINALIZE_SECTION_REQ：完全重写，对齐 writing-rules.md §2 的8种type（concept/method/model/case/issue/claim/entity/tool），分节required/mandatory严格按规则表；保留 moc/source 特殊type；旧type howto/principle/pitfall 作为历史兼容（给出迁移警告但不阻断）
- 新增 FINALIZE_DEPRECATED_TYPES 常量标识旧版type
- 导出列表补充新常量

**`scripts/kb_quality.py`：**
- cmd_finalize_check：未知type从"阻断报错"改为"警告不阻断"（存量自定义type不应卡死工具）；mandatory分节检查增加空列表保护（避免moc/source空mandatory误报）；新增 warnings 收集机制（废弃type警告/未知type警告归入warnings）；修复item["warnings"]被setdefault覆盖的bug（从赋值改为setdefault追加）
- cmd_validate（写盘前校验）：required_fields 移除 language/collected 类错误字段，新增 title/updated/source_refs；link_fields 新增 aliases/tags
- 分节提取 sections_found 提升到if外层，确保未知type时也能返回已找到的分节

**`_meta/templates/wiki-page-template.md`：**
- YAML 示例补上 `title` 字段（紧跟 id，注释说明"向量metadata依赖此字段"）
- summary 和 originality 字段顺序调整：originality 放在 summary 之前（与存量页字段顺序一致）
- aliases/tags 注释修正为"简单页可空"（FINALIZE_NULLABLE_FIELDS允许空）
- quality 注释补充"按 quality-rules.md 计算"

### 三、影响范围

- 修复后 finalize-check 对按新模板写的 method/tool/entity/model/case/issue/claim 类页面能正确识别type和分节
- 存量 howto/principle/pitfall 类型页面定稿时会给迁移警告但不阻断
- 现有按旧版模板写的页面需要补全 title/aliases/quality/originality/verification_status/updated 字段才能通过定稿校验（这些字段存量页98%已有，新页面需按新模板填写）
- 无命令行接口变更；无依赖变更

### 四、版本标记

- AGENTS.md：v1.4.2 → v1.4.3
- scripts/kb.py docstring：v1.4.2 → v1.4.3

---

## v1.4.2 | 2026-07-09

本轮聚焦：修复 ingest_inbox.py 三个 inbox 处理 bug（递归扫描误处理自身产物、辅助文件漏防、幂等分支误移动）。

### 一、递归扫描未排除 `.processed/`/`.failed/` 等脚本自身产物目录

- **现象**：使用 `--move-processed-to` 运行后再次执行 ingest_inbox.py，`.processed/YYYY-MM/` 下已处理的文件被 `rglob("*")` 递归扫描到，当作新 inbox 文件重复处理、重复移动，可能连锁导致 README.md 等治理文件被误移动
- **根因**：
  1. 第336行 `inbox.rglob("*")` 未排除隐藏目录和脚本自身产物目录
  2. 第507行空目录清理同样未排除隐藏目录，可能误删 `.processed/`、`.git/` 等
- **修复**：新增 `_is_skippable_dir(path, inbox_root)` 函数，递归扫描时跳过所有 `.` 开头的隐藏目录（`.processed/`、`.failed/`、`.venv/`、`.git/` 等）和 `__pycache__/`；空目录清理同样跳过隐藏/缓存目录

### 二、AUX_FILES 辅助文件列表不完整

- **现象**：`AGENTS.md`、`CHANGELOG.md`、`.gitignore` 等知识库治理文件不在辅助文件列表中，若不慎放入 inbox 子目录可能被当作素材处理
- **根因**：`AUX_FILES` 仅包含 `readme.md/index.md/.ds_store/thumbs.db` 4个，覆盖不全
- **修复**：扩展为8个：`readme.md`、`index.md`、`agents.md`、`changelog.md`、`.gitignore`、`.ds_store`、`thumbs.db`、`desktop.ini`

### 三、`dst.exists()` 幂等分支错误加入 moves_success

- **现象**：sources 目标已存在时（说明历史上已转换过），代码跳过转换但仍把源文件加入 `moves_success`，导致重复投放或误扫到的文件被移动到 `.processed/`
- **根因**：第381行 `moves_success.append((f, date_ym, raw_id))` 错误放置在幂等跳过分支
- **修复**：幂等跳过分支不再加入 moves_success，不移动已处理过的源文件

### 四、影响文件

- `scripts/ingest_inbox.py`：3处 bug 修复 + 空目录清理加固
- 命令行接口保持完全兼容；无依赖变更

### 五、版本标记

- `AGENTS.md`：v1.4.1 → v1.4.2
- `scripts/kb.py` docstring 版本号同步 v1.4.2
- `scripts/ingest_inbox.py` 文件头 docstring 补版本说明

---

## v1.4.1 | 2026-07-09

本轮聚焦：修复 v1.4 拆分后引入的两个运行时 bug（stdio 崩溃、import * 缺失符号）。

### 一、stdout/stderr 双包装导致"I/O operation on closed file"

- **现象**：`kb.py audit` / `kb.py status` 在 Python 3.12 下退出码为 0 但无任何输出
- **根因**：`kb.py` 与 `kb_utils.py` 均在模块顶层执行 `sys.stdout = TextIOWrapper(sys.stdout.buffer, encoding='utf-8')`，第二次包装时旧 wrapper 被 GC，底层 buffer 被关闭，argparse 写 help/子命令写 stdout 时崩溃且异常被静默吞掉
- **修复**：新增幂等守卫函数 `_ensure_utf8_stdio()`——
  - 已经是 utf-8 时直接跳过（避免双包装）；
  - 优先用 `stream.reconfigure(encoding='utf-8')`（Python 3.7+ 支持，不替换对象）；
  - 仅在必要时才 TextIOWrapper 包装 buffer
- **影响文件**：`kb.py`、`kb_utils.py`（都改为调用守卫函数）

### 二、`from kb_utils import *` 不导出下划线开头符号

- **现象**：`kb_quality.py` / `kb_admin.py` / `kb_index.py` / `kb_search.py` 用 `from kb_utils import *` 导入，但 `_split_frontmatter` / `_yaml_safe_load` / `_as_list` / `_as_str` / `_progress` 等工具函数以下划线开头，Python 默认不被 `import *` 导出，运行时 `NameError` 被静默吞掉，导致子命令无输出
- **修复**：在 `kb_utils.py` 显式定义 `__all__`，列出所有需要被子模块复用的下划线函数/常量，共 31 个符号
- **副作用**：同时补齐了 v1.4 拆分时遗漏的 4 个常量定义：
  - `_AUX_NAMES`：巡检/索引用到的辅助文件名集合（README/INDEX/AGENTS 等，避免 NameError）
  - `FINALIZE_REQUIRED_FIELDS`：定稿必填字段列表
  - `FINALIZE_NULLABLE_FIELDS`：可为空的字段集合（血缘三字段）
  - `FINALIZE_SECTION_REQ`：按知识页 type 的分节要求（concept/howto/principle/case/pitfall/moc/source）

### 三、版本标记

- `AGENTS.md`：v1.4 → v1.4.1
- `kb.py` 文件头 docstring 同步版本号
- 命令行接口保持完全兼容

---

## v1.4 | 2026-07-09

本轮聚焦：代码架构拆分（kb.py 拆分子模块）+ audit 巡检维度增强。

### 一、kb.py 拆分子模块（单一职责重构）

原 `kb.py` 89KB（约 2500+ 行），职责过重，Agent 阅读和定位 bug 时 token 消耗大、易触发 Read 工具 64KB 限制。

| 新文件 | 职责 | 包含子命令 |
|---|---|---|
| `kb_utils.py` | 公共工具函数和常量（解析/embedding/日志/进度/增量检测等）| 无命令，被其他模块导入 |
| `kb_search.py` | 检索/查重 | `search`, `dedup` |
| `kb_index.py` | 向量索引/归档/恢复/批量索引/清洗 | `index`, `batch-index`, `batch-ingest`, `ingest-source`, `archive`, `restore`, `cleanup-vectors` |
| `kb_quality.py` | 质量/校验/巡检/定稿 | `validate`, `finalize-check`, `fix-format`, `check-ids`, `set-status`, `audit`, `linkcheck` |
| `kb_admin.py` | 管理/状态 | `pending`, `status` |
| `kb.py` | 主入口（保留 argparse 注册）| 无新增，接口完全兼容 |

**兼容性**：命令行接口不变，所有原有命令和参数均保持；`requirements.txt` 不变。

### 二、audit 巡检增强三个维度

| 新增维度 | 说明 |
|---|---|
| `log_failures` | 统计 `log_entries` 中 `status='failed'` 的记录，按 `operation_type` 分组 |
| `duplicate_risk` | 按 frontmatter `title` 聚合，找出相同/空 title 的 kb_id，提示潜在重复 |
| `size_anomaly` | 检测过小（<500B）和过大（>50KB）的知识页文件 |

### 三、finalize-check 血缘规则修正

- 原规则：upstream+depends_on+related 全空 → 不通过
- 新规则：按 `lineage-rules.md §2.1`，纯一手案例/原始概念/领域根节点**可以全空**，改为**警告不阻断**
- `related` 非空但 upstream+depends_on 全空 → 仍阻断（必须修）

### 四、finalize-check --with-dedup Bug 修复

原实现 `db_client().__enter__()` 未保持上下文，导致 `QdrantLocal instance is closed`。
改为 `with db_client() as dedup_client:` 包裹主循环。

### 五、文档同步

| 文件 | 改动 |
|---|---|
| `AGENTS.md` | 版本 v1.3.3 → v1.4 |
| `scripts/README.md` | 4.1 命令表增加"模块"列，标注各命令所属子模块；`audit` 说明补全新增维度 |
| `CHANGELOG.md` | 新增本条目 |

---

## v1.3.3 | 2026-07-09

本轮聚焦：定稿流程工具化校验（写盘前拦截 frontmatter 问题）、check-ids 性能优化与字段检测、batch-index 跳过文件进 failures。

> 背景：实例项目批量向量化时，9 个知识页有 7 个 frontmatter 缺 id 字段（用了 kb_id 而非 id），写盘前无工具校验，到 batch-index 才发现"跳过"。根因：定稿流程的"写盘前校验"完全无工具支撑，靠 AI 自觉不可靠。

### 一、新增 `kb.py validate` 子命令（P0：写盘前校验）

| 检查项 | 说明 |
|---|---|
| frontmatter 存在性 | 有 `---` 分隔符 |
| YAML 语法合法性 | `yaml.safe_load` 不报错（兼容锚点/引号/列表）|
| 必填字段完整性 | id/type/title/status/domain/summary/created/maturity/valid_until/conflict_status |
| id 格式合规 | 匹配 `字母-数字[-数字...]`（兼容 kb-NNN 和 kb-YYYYMMDD-HHMMSS）|
| 关联字段值是纯 kb_id | 不含下划线标题后缀（检测文件名误填）|
| source_refs 非空 | 定稿条件 2 |
| 正文以 # 标题开头 | 写作规范 |
| 关联质量 | related 非空时 upstream+depends_on 至少一个非空（定稿条件 6）|

用法：`kb.py validate <file> --pre-write`（写盘前跑，通过输出 ✅，不通过输出 ⛔ + 违规明细）

### 二、check-ids 优化

| # | 改动 | 背景 |
|---|---|---|
| 1 | 加 stderr 进度输出（每 50 文件打一行）| 1000+ 文件无输出 |
| 2 | 轻量解析 `_parse_id_domain_only`（只取 id+domain，不完整 parse_md 全部字段）| 200+ 文件全量 parse 浪费 |
| 3 | ID 格式正则兼容多段 `^([A-Za-z]+)(-\d+)+$`（kb-YYYYMMDD-HHMMSS）| 旧正则 `^([A-Za-z]+)-(\d+)$` 不匹配多段 ID |
| 4 | `no_id_files` 改为含原因的结构 `[{"file","reason"}]` | 只列文件名不知道原因 |
| 5 | 新增 `parse_failures` 字段（YAML 解析失败的文件）| 原来默默跳过不报告 |

### 三、batch-index / _index_files 跳过文件进 failures

| # | 改动 | 背景 |
|---|---|---|
| 1 | `_index_files`：无 YAML/id 的文件进 `failures` 并标注原因 | 原来只 stderr 提示"跳过"，JSON 的 failures 不含这些文件，AI 看不到 |
| 2 | `_batch_core`：同步改进跳过原因文案 | 同上 |

### 四、新增 `kb.py finalize-check` 子命令（批量定稿审核）

| 检查项 | 对应定稿条件 | 说明 |
|---|---|---|
| 必填字段完整 | 条件 1 | 19 个字段（11 血缘字段+summary+核心元数据），nullable 字段允许空 |
| source_refs 非空 | 条件 2 | 有来源 |
| required+mandatory 分节 | 条件 3 | 按 type 检查正文 `##` 分节（8 种 type 各有 required/mandatory 分节表，模糊匹配）|
| 查重 | 条件 4 | 可选 `--with-dedup`（每文件 dedup 一次，需向量库在线）|
| 正文主体为中文 | 条件 5 | 中文字符占比 ≥30%（去掉代码块/链接后计算）|
| 血缘有效 | 条件 6 | upstream+depends_on 不应同时为空（related 非空时需有强关联）|

用法：`kb.py finalize-check <dir> [--with-dedup] [--status draft]`，输出每文件 6 条件逐项通过/不通过 + 汇总。

### 五、新增 `kb.py set-status` 子命令（批量改 status，零 token）

审核与执行分离：`finalize-check` 审核通过后，用户确认，用本命令批量改 status（工具完成，不耗 Agent token）。

| 特性 | 说明 |
|---|---|
| 默认预览 | 不加 `--apply` 只列出将改的文件，不写盘 |
| 正则替换单行 | 只改 `^status: xxx` 行，不 yaml.dump（避免锚点/格式变化），不动正文/其他字段 |
| `--from` 过滤 | 只改指定状态的文件（如 `--from draft` 只改 draft）|
| 进度输出 | 每 50 文件打 stderr 进度行 |

用法：
```bash
kb.py set-status <dir> --from draft --to active          # 预览
kb.py set-status <dir> --from draft --to active --apply   # 执行
```

### 六、文档同步

| # | 文件 | 改动 |
|---|---|---|
| 1 | `AGENTS.md` | G 节新增"提纯-写盘前校验"+"提纯-定稿审核"+"提纯-批量定稿"三行；check-ids 行补说明；版本 v1.3.2->v1.3.3 |
| 2 | `scripts/README.md` | 4.1 命令表新增 `validate`/`finalize-check`/`set-status`/`check-ids` 四行 |
| 3 | `CHANGELOG.md` | 新增本条目 |

### 七、设计原则沉淀

- **写盘前校验（P0）**：定稿流程从"写盘后发现问题"变为"写盘前就拦住"。`validate --pre-write` 是定稿的强制前置步骤。
- **定稿审核工具化**：`finalize-check` 把 6 个定稿条件从"靠 AI 自觉"变为"工具强制检查"，238 篇批量定稿不再靠人工逐篇核对。
- **跳过即失败**：batch-index 遇到无 id 文件不再"默默跳过"，而是进 failures 并标注原因，AI 能看到并修复。

---

## v1.3.2 | 2026-07-09（热修复）

本轮聚焦：YAML frontmatter 解析从正则改为 `yaml.safe_load`，根治锚点/引用污染导致的 id 错乱。

> 背景：实例项目批量向量化时，AI 用 `yaml.dump()` 修复 frontmatter 产生 YAML 锚点（`&id001`/`*id001`），旧 `parse_md` 用正则解析会把 `id: &id001 kb-xxx` 取到 `&id001` 而非 `kb-xxx`，导致向量 id 错乱、upsert 失败。根因是正则无法理解 YAML 标准语法（锚点/引用/引号/多行列表）。

| # | 文件 | 变更 | 背景 |
|---|---|---|---|
| 1 | `kb.py` · `parse_md` | 重写为 `yaml.safe_load` 解析 frontmatter；新增 `_split_frontmatter`/`_yaml_safe_load`/`_as_list`/`_as_str` 辅助函数；解析失败不抛异常、不中断批处理 | 正则解析 YAML 不兼容锚点/引用，`id: &id001 kb-xxx` 被取到 `&id001` |
| 2 | `kb.py` · `cmd_audit` | 入向引用提取（upstream/depends_on/related）改用 `yaml.safe_load`，回退正则兜底 | 同上，锚点引用 `*id001` 会被正则当字面值 |
| 3 | `kb_common.py` | 新增 `_parse_yaml_fm`/`_check_b5_yaml` 辅助函数；`normalize_markdown` 和 `detect_format_violations` 的 B5 校验改用 `yaml.safe_load` | 正则 `^k:\s*\S` 对 `id: &id001` 误判为"有值" |
| 4 | `ingest_inbox.py` · `parse_old_frontmatter` | 优先 `yaml.safe_load`，缺 yaml 时回退正则（ingest_inbox 不硬依赖 pyyaml）| 旧 web clipping frontmatter 也可能含锚点 |
| 5 | `AGENTS.md` | 版本 v1.3.1 -> v1.3.2 | 本轮收口 |

**兼容性**：
- PyYAML 已在 `requirements.txt`（v1.0 起就有），kb.py/kb_common.py 直接 import；
- ingest_inbox.py 保持"缺 yaml 优雅降级"设计（try/except 回退正则）；
- 所有 YAML 解析失败时回退正则兜底，不会中断批处理。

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
