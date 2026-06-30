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

| 子命令 | 对应工作流 | 示例 |
|---|---|---|
| `search` | 检索对话/生成报告 | `kb.py search "什么是RAG" --topk 5 --status active` |
| `index` | 提纯/知识更新 | `kb.py index <md>` 或 `kb.py index --all` |
| `dedup` | 提纯查重 | `kb.py dedup --text "摘要"` 或 `--file <md> --exclude <kb_id>` |
| `ingest-source` | 清洗入库 | `kb.py ingest-source <raw_md>` |
| `batch-index` | **批量**提纯/重索引（增量） | `kb.py batch-index <knowledge目录> [--resume] [--force] [--batch-size 64]` |
| `batch-ingest` | **批量**清洗入库（增量向量化） | `kb.py batch-ingest <sources目录> [--resume] [--force] [--batch-size 64]` |
| `archive` | 归档 | `kb.py archive <kb_id> --original-path <路径>` |
| `restore` | 恢复 | `kb.py restore <kb_id> --file <md>` |
| `audit` | 巡检 | `kb.py audit`（文件↔向量一致性 + metadata 异常）|
| `status` | 通用 | `kb.py status`（各 collection 点数 + 日志统计）|
| `pending` | 提纯状态流转 | `kb.py pending <raw_id> --status <processing\|done\|failed>` |
| `cleanup-vectors` | 清理孤儿向量 | `kb.py cleanup-vectors --collection <名称>` |

所有命令输出 JSON；写类命令自动写 `log_entries`，`search` 自动写 `search_log`。
AI 调用规范见知识库根目录 `AGENTS.md` 第 G 节。

### 4.2 ingest_inbox.py — inbox→sources 批量转换工具（独立脚本）

职责只管**文件格式转换 + 写 pending_raw**，不碰向量化（向量化交给 `kb.py batch-ingest`，职责分离）。

调用：`python scripts/ingest_inbox.py <inbox目录> [--sources-dir <目录>] [--db <logs.db>] [--dry-run]`

| 内置转换 | 说明 |
|---|---|
| `.md`/`.zh.md` | 剥离旧 frontmatter + SVG 噪音 → 生成新 frontmatter（raw- id）|
| `.ipynb` | JSON 解析 → 提取 markdown/code cells（跳过 outputs）→ 生成 .md |

外部工具路由（预留接口，未实现则报告"需安装"）：PDF→pdf_extract.py、Word/Excel/PPT→office_extract.py、图片→ocr_extract.py、音视频→asr_extract.py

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
