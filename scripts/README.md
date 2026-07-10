# 知识库运行环境与脚本说明

本目录是知识库的**运行支撑层**：embedding 向量化 + Qdrant 向量库 + SQLite 日志的脚本与环境。

## 1. 环境要求

| 项 | 要求 | 说明 |
|---|---|---|
| Python | **3.12**（推荐）| 3.14 onnxruntime 支持不成熟；3.10/3.11 亦可 |
| VC++ 运行时 | **≥ 14.38** | 必须！否则 onnxruntime DLL 加载失败。装最新 [VC++ 2015-2022 x64](https://aka.ms/vs/17/release/vc_redist.x64.exe) |
| venv | `KnowledgeBase/.venv/` | 依赖隔离，由 `setup.ps1` 自动重建（不随模板复制）|

## 2. 新建知识库：复制模板 + 一键启用（推荐）

本 KnowledgeBase 目录是**可复制模板**。复制到任意新路径后，数据/规则/模型缓存都跟着走，
脚本均使用相对路径自动适配。**唯一需要重建的是 `.venv`**（含绝对路径，不可移植）——`setup.ps1` 会自动处理。

```powershell
# 1. 复制整个 KnowledgeBase 目录到新位置
# 2. 在 scripts/ 目录运行一键脚本（自动建 venv + 装依赖 + 初始化存储）
powershell -ExecutionPolicy Bypass -File setup.ps1
# 3. 完成。（如需验证：用下方"手动步骤"的第 4 步跑 run_slice.py）
```

> ⚠️ **运行前必看｜Python 路径适配**：`setup.ps1` 第 16 行 `$PythonExe` 写死为 `D:\Apps\Python312\python.exe`。
> 若你的 Python 3.12 不在此路径，脚本第 27 行的存在性检查会直接报红并 `exit 1`，venv/依赖/存储**都不会执行**。换机器时务必先改这一行。
>
> **第 1 步 — 查出真实路径**（任选其一，在 PowerShell 运行）：
> ```powershell
> py -3.12 -c "import sys; print(sys.executable)"   # 推荐：精确锁定 3.12
> where.exe python                                   # 列出所有 python.exe
> ```
> **第 2 步 — 改脚本**：用编辑器打开 `setup.ps1`，把第 16 行改为查到的路径，例如：
> ```powershell
> $PythonExe = 'C:\Python312\python.exe'
> ```
> 保存后再运行 `setup.ps1` 即可。（不想改脚本时，可改用下方第 3 节「手动步骤」，把命令里的 python 路径替换为你的真实路径逐条执行。）

> **可移植清单**：✅ `_meta/` ✅ 知识页/INDEX ✅ `.qdrant/`（含模型缓存）✅ `logs.db` ✅ `scripts/`（相对路径）
> **不可移植**：❌ `.venv/`（由 setup.ps1 在新位置重建）

## 3. 手动步骤（setup.ps1 的等价操作，排障时用）

```powershell
# 1) 建 venv（用 Python 3.12）
D:\Apps\Python312\python.exe -m venv <KB路径>\.venv

# 2) 装依赖
<KB路径>\.venv\Scripts\python.exe -m pip install -r <KB路径>\scripts\requirements.txt

# 3) 初始化存储（已存在会跳过；复制带来的 logs.db/.qdrant 可直接复用）
<KB路径>\.venv\Scripts\python.exe <KB路径>\scripts\init_sqlite.py
<KB路径>\.venv\Scripts\python.exe <KB路径>\scripts\init_qdrant.py

# 4) 端到端验证（向量化知识页 + 混合检索）
<KB路径>\.venv\Scripts\python.exe <KB路径>\scripts\run_slice.py
```

## 4. 文件清单

| 文件 | 作用 |
|---|---|
| `setup.ps1` | **一键启用**：重建 venv + 装依赖 + 初始化存储（纯 ASCII，避免 PS5 编码坑）|
| `kb.py` | **向量操作工具**：12 子命令，知识库日常增删改查的统一入口（详见下方第 4.1）|
| `ingest_inbox.py` | **inbox→sources 批量转换工具**：自动处理 .md/.zh.md（去SVG噪音+换frontmatter）、.ipynb（跳outputs转md）；PDF/图片等路由到外部工具（预留）。职责只管文件转换+写pending_raw，不碰向量化 |
| `kb_common.py` | 公共模块：Qdrant client + embedding 封装（路径基于知识库根，可移植）|
| `init_sqlite.py` | 初始化 `_meta/logs.db`（4 表，相对路径）|
| `init_qdrant.py` | 初始化 `.qdrant`（4 collection，dense+sparse）|
| `run_slice.py` | 早期端到端验证脚本（向量化+混合检索冒烟测试，保留作参考）|
| `requirements.txt` | 依赖冻结清单（无 BOM，可直接 pip install -r）|

> 模板根目录另有 `.gitignore`，已忽略 `.venv/`、`__pycache__/`、锁文件与 `._*` 垃圾。

### 4.1 kb.py — 向量索引操作工具

知识库日常运维的统一命令行入口。**只管向量索引 + SQLite 日志**，md 文件读写由文件系统 MCP 负责（职责分离）。
知识页正文按 `## 小节` 切 chunk，每节一个向量；按 `kb_id` 幂等 upsert（重复执行安全）。

调用前缀：`.venv\Scripts\python.exe scripts\kb.py <子命令>`

> v1.4 起，`kb.py` 拆分为 `kb_search.py` / `kb_index.py` / `kb_quality.py` / `kb_admin.py` 四个子模块，命令行接口保持不变，便于维护和 Agent 单文件阅读。

| 子命令 | 模块 | 对应工作流 | 示例 |
|---|---|---|---|
| `search` | search | 检索对话/生成报告 | `kb.py search "什么是RAG" --topk 5 --status active` |
| `dedup` | search | 提纯查重 | `kb.py dedup --text "摘要"` 或 `--file <md> --exclude <kb_id>` |
| `index` | index | 提纯/知识更新 | `kb.py index <md>` 或 `kb.py index --all` |
| `ingest-source` | index | 清洗入库 | `kb.py ingest-source <raw_md>` |
| `batch-index` | index | **批量**提纯/重索引（增量 + 流式批处理） | `kb.py batch-index <knowledge目录> [--force] [--resume] [--batch-size 16] [--pipeline-batch 256] [--quiet]` |
| `batch-ingest` | index | **批量**清洗入库（增量 + 流式批处理） | `kb.py batch-ingest <sources目录> [--force] [--resume] [--batch-size 16] [--pipeline-batch 256] [--quiet]` |
| `archive` | index | 归档 | `kb.py archive <kb_id> --original-path <路径>` |
| `restore` | index | 恢复 | `kb.py restore <kb_id> --file <md>` |
| `cleanup-vectors` | index | 清理孤儿向量 | `kb.py cleanup-vectors --collection <名称>` |
| `fix-format` | quality | 格式合规修复（**默认预览**，`--apply` 才执行） | `kb.py fix-format <目录或文件> [--level standard] [--apply] [--no-reindex] [--target auto]` |
| `validate` | quality | 写盘前校验（frontmatter 语法/字段/id格式/关联/正文）| `kb.py validate <file> [--all] [--pre-write]` |
| `finalize-check` | quality | 批量定稿审核（6条件：字段+来源+分节+查重+中文+血缘）| `kb.py finalize-check <dir> [--with-dedup] [--status draft]` |
| `set-status` | quality | 批量改 status 字段（零 token；默认预览，`--apply` 执行）| `kb.py set-status <dir> --from draft --to active [--apply]` |
| `check-ids` | quality | ID 冲突检查（含进度+字段缺失检测） | `kb.py check-ids [dir]` |
| `audit` | quality | 巡检 | `kb.py audit`（一致性+metadata+血缘+格式+manifest+失败日志+重复风险+大小异常）|
| `linkcheck` | quality | 悬空双链检测 | `kb.py linkcheck` |
| `status` | admin | 通用 | `kb.py status`（各 collection 点数 + 日志统计）|
| `pending` | admin | 提纯状态流转 | `kb.py pending <raw_id> --status <processing\|done\|failed>` |

所有命令输出 JSON；写类命令自动写 `log_entries`，`search` 自动写 `search_log`。
AI 调用规范见知识库根目录 `AGENTS.md` 第 G 节。

### 4.2 ingest_inbox.py — inbox→sources 批量转换工具（独立脚本）

职责只管**文件格式转换 + 写 pending_raw**，不碰向量化（向量化交给 `kb.py batch-ingest`，职责分离）。

调用：`python scripts/ingest_inbox.py <inbox目录> [--sources-dir <目录>] [--db <logs.db>] [--dry-run] [--move-processed-to <目录>] [--move-failed-to <目录>]`

| 内置转换 | 说明 |
|---|---|
| `.md`/`.zh.md` | 剥离旧 frontmatter + SVG 噪音 → 生成新 frontmatter（raw- id）|
| `.ipynb` | JSON 解析 → 提取 markdown/code cells（跳过 outputs）→ 生成 .md |

外部工具路由（预留接口，未实现则报告"需安装"）：PDF→pdf_extract.py、Word/Excel/PPT→office_extract.py、图片→ocr_extract.py、音视频→asr_extract.py

#### inbox 原文件处理（v1.1 起）

**默认行为**：转换完成后，inbox 原文件**保留在原位置不动**（向后兼容旧用法）。

如需同时清理 inbox，使用以下可选参数：

| 参数 | 行为 |
|---|---|
| `--move-processed-to <目录>` | 转换成功且 sources 已写入的原文件，移动到该目录下 `<YYYY-MM>/` 子目录（推荐：`00-inbox/.processed/`）|
| `--move-failed-to <目录>` | 转换失败 / 需外部工具的原文件，移动到该目录下 `<YYYY-MM>/` 子目录（推荐：`00-inbox/.failed/`）|

> ⚠️ **移动而非删除**——符合"不物理删除知识资产"原则，文件可恢复。
> ⚠️ **只移成功项**：`--move-processed-to` 不会动失败/需外部工具的文件，避免误清未处理资料。
> ⚠️ **同名防覆盖**：目标目录已存在同名文件时自动追加 `__dup<N>` 后缀。

输出 JSON 报告新增字段：`moved_processed`、`moved_failed`、`moved_processed_errors`、`moved_failed_errors`（仅当参数指定时出现）。

> **格式规范化**：转换时自动对生成的 Raw 正文调用 `normalize_markdown(level="standard")`（见 4.3），规范表格/标题/代码块空行等。报告字段 `normalize_violations_total`（B5/B6 只报告项数量）、`normalize_available`（依赖是否就绪）。

### 4.3 normalize_markdown — Markdown 格式规范化（共享规则，kb_common.py）

**单点定义，三处复用**：`ingest_inbox.py` 转换 / `kb.py fix-format` / `kb.py audit` 检测，确保规则一致。

**为什么需要**：外部资料（网页剪藏、导出文档）常不符合 GFM 严格规范——典型如**表格上下方缺空行导致整个表格不渲染**、标题/代码块紧贴正文。该函数把这类问题在入库时自动修正，并作为巡检指标常态化监控。

**三档级别**（`level` 参数）：

| 级别 | 范围 | 适用 |
|---|---|---|
| `minimal` | 仅 A1~A4（核心空行规范）| 最保守 |
| `standard`（默认）| A 全档(A1~A10) + B1/B3/B5/B6 | 推荐，解决 95% 问题 |
| `aggressive` | standard + 预留 B2/B4/B7（当前未实现，等同 standard）| 团队约定后扩展 |

**A 档（格式规范，必做，不改语义）**：

| 编号 | 规则 |
|---|---|
| A1/A2 | 表格前/后加空行（GFM 表格渲染的关键）|
| A3/A4 | 标题前/后加空行 |
| A5/A6 | 代码块前/后加空行 |
| A7 | 列表前加空行 |
| A8 | 连续空行压缩为 1 个 |
| A9 | 文末统一单换行 |
| A10 | 行尾空白裁剪（**保留恰好 2 个尾空格的硬换行**）|
| —  | 水平分隔线 `---`/`***`/`___` 前后加空行（避免上一行被误解析为 setext 标题）|

**B 档（standard 默认含 B1/B3/B5/B6）**：

| 编号 | 规则 | 说明 |
|---|---|---|
| B1 | HTML 残留剥离 | 清 `<svg>`/`<script>`/`<style>` 等噪音；**保留** `<details>/<sub>/<sup>/<br>/<mark>/<kbd>` 等有用标签 |
| B3 | 分隔符规范化 | `***`/`___` → `---` |
| B5 | YAML frontmatter 校验 | **只报告不修改**：缺 id/type/title/status/created/summary 时记入 violations |
| B6 | 图片相对路径检测 | **只报告不修改**：相对路径图片文件不存在时记入 violations（需传 `file_dir`）|

**C 档（全角空格/中英文空格/标点统一等"内容编辑"）：永不自动做**——属于内容编辑而非格式规范，交由人或专门任务处理。

**安全保证**：
- 仅规范正文，**不动 YAML frontmatter**；
- **代码围栏（```/~~~）内的内容原样保留**，不会误改其中的表格符号或 `***`；
- **幂等**：对已规范文件再次运行无变化。

**fix-format 两步走：默认预览 → --apply 执行（落实"先看后改"）**：
- **默认预览态**：`kb.py fix-format <目录>` **不改动任何文件**，只输出每个待改文件的改动行数 + **前 3 个 diff 片段（hunk）** + 只报告类 violations，末尾 `hint` 提示如何执行；
- **执行态**：确认预览无误后，重跑并加 `--apply` 才实际写盘，并**默认自动重建对应向量**（sources/knowledge 按文件所属层自动判断）；
- `--dry-run` 为兼容别名（默认已是预览，加不加都只预览）；
- `--no-reindex` 仅在 `--apply` 时有意义：写盘但不重建向量（报告 `reindex.reason` 会提示需手动重建）；
- 兜底：即使忘了重建，`kb.py audit` 的 **`manifest_hash_drift`** 检测项会发现"文件改了但向量未重建"的所有情况。

> 推荐流程：`kb.py fix-format 01-sources`（看预览）→ 核对 diff → `kb.py fix-format 01-sources --apply`（执行）。

### 4.4 性能与内存调优

v1.2 起批处理（`batch-index`/`batch-ingest`）采用**流式 pipeline**，内存峰值可控，提供两个参数供不同机器调优：

| 参数 | 默认值 | 作用 | 调优建议 |
|---|---|---|---|
| `--batch-size <N>` | 16 | fastembed **内部** embedding mini-batch（单次推 GPU/CPU 的条数）| 小内存/集显机器设 8；大内存独显机器可试 32；OOM 时自动降 |
| `--pipeline-batch <N>` | 256 | **流式 pipeline** 单次 embed+upsert 的 chunks 数量（控制内存峰值关键）| 内存 < 8GB 设 64/128；16GB+ 内存 + 独显可试 512；**OOM 时内部自动减半重试** |
| `--quiet` | 关 | 关闭 stderr 进度输出 | 日志采集场景 |
| `--resume` | 关 | 断点续传（跳过 log_entries 已成功的 kb_id）| 进程崩溃后恢复重跑时用 |
| `--force` | 关 | 忽略 manifest 强制全量重建 | 模板升级/模型更换时用 |

**进度输出**：默认每 5 个文件打印 stderr 进度行（含 ok/failed/chunks/elapsed/eta/pipeline），stdout 保持 JSON 纯净。

**OOM 自动降级**：若 `pipeline-batch` 太大导致 numpy/onnxruntime 内存分配失败，批处理会**自动减半重试**（256→128→64→32→16，最多 4 次），无需人工调参重试。降级时 stderr 会打印：
```
[index_vector] ⚠ 内存不足（batch=256），降级为 128 重试…
```

**GPU/CPU 可见性**：初始化 embedding 模型时 stderr 会打印实际 provider：
```
[embedding] dense=intfloat/multilingual-e5-large sparse=Qdrant/bm25 provider=DmlExecutionProvider (dense_dim=1024)
```
若看到 ⚠ 警告"DirectML GPU 不可用"，表示当前使用 CPU 推理（速度约为 GPU 的 1/2-1/3）。

**audit 性能**：v1.2 起 `kb.py audit` 单遍扫描文件（消除重复 IO）+ metadata 分页+chunk0 过滤，大库巡检速度提升 3-4 倍，不会漏检。

## 5. 关键设计

- **embedding**：dense=`intfloat/multilingual-e5-large`（1024维多语言）+ sparse=`Qdrant/bm25`
  - 原设计为 BGE-M3，因 fastembed 无其 ONNX 版改用同维度 E5；如需换回需装 torch 版 FlagEmbedding
- **模型缓存**：`.qdrant/fastembed_cache/`（随知识库持久化，约 4.3GB，避免重复下载）
- **混合检索**：dense + sparse 双路召回 → RRF 融合
- **存储**：Qdrant 嵌入式（无独立服务）+ SQLite 单文件

## 6. 持久化边界

| 内容 | 位置 | 持久 |
|---|---|---|
| 向量数据 | `.qdrant/collection/` | ✅ |
| 模型缓存 | `.qdrant/fastembed_cache/` | ✅ |
| 日志库 | `_meta/logs.db` | ✅ |
| venv 依赖 | `.venv/` | ⚠️ 绑定 Python 3.12，不随模板复制，由 setup.ps1 重建 |

## 7. 常见问题

- **运行 setup.ps1 报 `[X] Python not found: D:\Apps\Python312\python.exe`**：Python 3.12 不在脚本默认路径。按第 2 节「Python 路径适配」用 `py -3.12 -c "import sys; print(sys.executable)"` 查出真实路径，改 `setup.ps1` 第 16 行 `$PythonExe` 即可
- **onnxruntime DLL 加载失败**：VC++ 运行时过旧（< 14.38），装最新 VC++ Redistributable 即可
- **pip install -r 装不上/只装一个包**：requirements.txt 带了 UTF-8 BOM；本模板已生成为无 BOM，若自行用 `Out-File` 重新导出需加 `-Encoding ascii` 或用 `[IO.File]::WriteAllLines`
- **Could not find config.json**：模型缓存不完整（复制时符号链接丢失）。可补全缺失的小 json，或删除 `.qdrant/fastembed_cache/` 让其联网重新下载
- **setup.ps1 报 ParserError / 乱码**：勿在该脚本内加中文（PS5 对无 BOM 的 UTF-8 中文易误判编码）；当前脚本为纯 ASCII
- **退出时 QdrantClient __del__ 报错**：嵌入式模式解释器退出顺序问题，不影响数据，可忽略
