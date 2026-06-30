# 拾光 · 个人知识库

> **在时间的长河中打捞被遗忘的真知，每一份知识都是光阴沉淀的结晶。**

一个由 AI 维护的个人知识库。AI 通过 `AGENTS.md` 作为操作入口，按 `_meta/` 下的规则与流程进行采集、提纯、检索、治理。

## 产品介绍

**拾光** 是一款面向个人成长与终身学习的 AI 驱动知识库。

它基于 **LLM WIKI** 的架构理念设计——以 AI Agent 为引擎驱动知识的采集、提纯、关联与检索，让碎片化的信息沉淀为结构化的个人知识图谱。

| 维度 | 说明 |
|---|---|
| **设计理念** | LLM WIKI：以大语言模型为认知引擎，AI Agent 负责知识生产的全链路自动化 |
| **驱动引擎** | AI Agent：采集→提纯→入库→检索→治理，每个环节由 Agent 按规则执行 |
| **核心价值** | 在时间的长河中打捞被遗忘的真知，每一份知识都是光阴沉淀的结晶 |
| **适用场景** | 个人成长、终身学习、专业领域知识沉淀、跨领域知识关联 |

### 架构理念

```
LLM WIKI 架构 = 大语言模型（认知）+ AI Agent（执行）+ 知识图谱（沉淀）
```

- **认知层**：LLM 理解语义、生成摘要、判断关联、提纯知识
- **执行层**：AI Agent 按 AGENTS.md 规则驱动 6 大场景（规划/工程/设计/拆解/构建/更新）
- **沉淀层**：知识页 + 向量索引 + 血缘图谱，构成可持续生长的个人知识网络

### 知识生命周期

```
采集（inbox→sources）→ 提纯（sources→knowledge）→ 检索（hybrid 混合检索）
     ↕                                                      ↕
   治理（巡检/归档/回流）←—————————— AI Agent 全链路驱动 ←——
```

## 快速开始（初始化）

本目录是**可复制模板**。新建一个知识库只需两步：

1. 复制整个 `KnowledgeBase/` 目录到目标位置（数据/规则/模型缓存随之迁移）；
2. 进入 `scripts/` 运行一键脚本，自动重建 venv + 装依赖 + 初始化存储：

   ```powershell
   powershell -ExecutionPolicy Bypass -File setup.ps1
   ```

> ⚠️ 运行前确认 Python 3.12 路径：`setup.ps1` 默认用 `D:\Apps\Python312\python.exe`，若你的 Python 不在此路径会直接报错退出。先用 `py -3.12 -c "import sys; print(sys.executable)"` 查出真实路径，改 `setup.ps1` 第 16 行 `$PythonExe` 即可（详见 [`scripts/README.md`](scripts/README.md) 第 2 节）。

> 仅 `.venv/` 不可移植（含绝对路径），由 `setup.ps1` 自动重建；其余全部跟随复制即用。

**环境要求**：Python 3.12（推荐）、VC++ 运行时 ≥ 14.38。
**详细说明**（环境要求 / 手动步骤 / 脚本清单 / `kb.py` 命令 / 常见问题）见 → [`scripts/README.md`](scripts/README.md)。

## 数据库与存储要求

本知识库使用两个本地数据库，均**随模板复制即用、无需独立安装服务**：

| 数据库 | 类型 | 版本要求 | 用途 | 说明 |
|---|---|---|---|---|
| **Qdrant** | 向量库（嵌入式） | `qdrant-client==1.18.0` | 存储知识/来源/归档/标签向量 | 嵌入式本地模式（`.qdrant/` 文件夹），**单进程独占**，无独立服务进程 |
| **SQLite** | 关系库（单文件） | Python 3.12 内置 `sqlite3`（引擎 ≥ 3.35） | `_meta/logs.db`：操作日志 / 检索日志 / 待提纯状态 | 启用 **WAL 模式**，减少 journal 残留；无需单独安装 |

**Embedding 模型**（向量化依赖，由 `fastembed==0.8.0` 加载）：

| 模型 | 用途 | 维度 | 缓存位置 |
|---|---|---|---|
| `intfloat/multilingual-e5-large` | dense 稠密向量（多语言含中文） | 1024 | `.qdrant/fastembed_cache/`（约 4.3GB，随库持久化）|
| `Qdrant/bm25` | sparse 稀疏向量（关键词） | — | 同上 |

> ⚠️ **版本一致性**：向量维度固定 `1024`，与 e5-large 绑定；更换 embedding 模型需同步重建全部向量。
> ⚠️ **并发限制**：嵌入式 Qdrant 同一时刻仅允许一个进程打开 `.qdrant/`，命令行与应用不可同时运行。
> 完整依赖见 [`scripts/requirements.txt`](scripts/requirements.txt)，关键设计见 [`scripts/README.md`](scripts/README.md) 第 5 节。

## 目录结构

| 目录 | 用途 |
|---|---|
| `AGENTS.md` | AI 操作入口（最高优先级，每个任务先读）|
| `00-inbox/` | 临时收集区（待整理素材）|
| `01-sources/` | 原始资料层（S0 事实来源）|
| `02-knowledge/` | 正式知识层（含 INDEX.md 全局导航 + 各领域 MOC）|
| `03-archive/` | 归档层（可恢复）|
| `04-outputs/` | AI 产出层（报告/回答，可清理）|
| `_meta/` | 治理文件：rules/（规则）、maintenance/（流程）、templates/（模板）、logs.db |
| `.qdrant/` | 向量库（嵌入式）|

## 使用方式

- **投喂资料**：将需要提纯的原始资料放入 `00-inbox/` 目录，对 AI 说"帮我处理 inbox 下的文档"
- **AI 操作**：先读 `AGENTS.md`，按用户意图路由到对应原子操作并加载规则
- **浏览入口**：`02-knowledge/INDEX.md`
- **任何文件写操作需用户单次授权**（见 `AGENTS.md` 铁律）

### AI 工具配置（日常知识维护）

知识库的日常维护（采集、提纯、检索、治理）基于 AI 编程工具驱动。选定知识库目录作为工作区后，需配置 **SQLite MCP** 以支持 AI 读写 `logs.db`（pending_raw 状态流转、操作日志）。

| 工具 | SQLite MCP | 状态 | 说明 |
|---|---|---|---|
| **Trae**（推荐）| ✅ 已验证 | 稳定 | 官方内置 SQLite MCP，配置简单，体验最佳 |
| WorkBuddy | ✅ 理论支持 | 未测试 | 理论上支持 MCP 协议即可，暂未实测 |
| ZCode | ✅ 理论支持 | 未测试 | 同上 |
| Claude Desktop | ✅ 理论支持 | 未测试 | 同上 |

> 其他支持 MCP 协议的 AI 工具理论上均可使用，配置 SQLite MCP 后即可驱动知识库。如遇兼容性问题，推荐切换至 Trae。

### Obsidian 浏览（知识图谱 + 日常阅读）

知识库天然兼容 [Obsidian](https://obsidian.md/)——双链 `[[]]`、反向链接、关系图谱开箱即用：

- 用 Obsidian 打开知识库根目录作为 Vault
- `02-knowledge/INDEX.md` 是全局导航入口
- 各领域 MOC 是领域入口
- 正文 `[[kb-id_标题|标题]]` 双链自动建立知识图谱连线
- 反向链接面板可查看"谁引用了本页"
- 关系图谱视图可视化知识网络

> Obsidian 仅用于浏览和图谱可视化，知识的生产与维护仍由 AI 工具完成。

## 原则

- 文件是真相源，向量是派生索引
- 单一职责、可追溯、渐进披露
- 不物理删除知识资产（归档可恢复）
