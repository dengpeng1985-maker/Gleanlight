"""知识库 - 公共模块：Qdrant 嵌入式 client + embedding 封装

embedding 选型：
- dense:  intfloat/multilingual-e5-large (1024维, 多语言含中文, ONNX 免 torch)
- sparse: Qdrant/bm25 (关键词稀疏向量)
说明：原设计 BGE-M3 在 fastembed 无 ONNX 版，改用同维度多语言 E5。

路径策略：全部基于知识库根目录（脚本所在目录的上一级），可移植。
- 向量库：  <KB>/.qdrant
- 模型缓存：<KB>/.qdrant/fastembed_cache（随知识库持久化，避免重复下载）
"""
import pathlib
import sqlite3
import onnxruntime as ort
from contextlib import contextmanager
from qdrant_client import QdrantClient
from fastembed import TextEmbedding, SparseTextEmbedding

# v1.3.2：YAML frontmatter 解析改用 yaml.safe_load（兼容锚点/引用/引号/列表等标准语法）
try:
    import yaml as _yaml
    _HAS_YAML = True
except ImportError:
    _yaml = None
    _HAS_YAML = False

# 知识库根 = 本文件所在 scripts/ 的上一级
KB_ROOT = pathlib.Path(__file__).resolve().parent.parent
QDRANT_PATH = str(KB_ROOT / ".qdrant")
CACHE_DIR = str(KB_ROOT / ".qdrant" / "fastembed_cache")
DB_PATH = str(KB_ROOT / "_meta" / "logs.db")

DENSE_MODEL = "intfloat/multilingual-e5-large"
SPARSE_MODEL = "Qdrant/bm25"
DENSE_DIM = 1024

COLLECTIONS = ["knowledge_vectors", "sources_vectors", "archive_metadata", "tags_vectors"]

_dense = None
_sparse = None

def _auto_providers():
    """运行时检测可用 provider：DirectML GPU 优先，不可用时降级 CPU。"""
    available = set(ort.get_available_providers())
    if "DmlExecutionProvider" in available:
        return ["DmlExecutionProvider", "CPUExecutionProvider"]
    return ["CPUExecutionProvider"]

_models_initialized = False  # 首次初始化标记，避免重复打印 provider

def get_models():
    global _dense, _sparse, _models_initialized
    providers = _auto_providers()
    if _dense is None:
        _dense = TextEmbedding(
            model_name=DENSE_MODEL, cache_dir=CACHE_DIR,
            providers=providers,
        )
    if _sparse is None:
        _sparse = SparseTextEmbedding(
            model_name=SPARSE_MODEL, cache_dir=CACHE_DIR,
            providers=providers,
        )
    if not _models_initialized:
        _models_initialized = True
        # 打印到 stderr：stdout 保留 JSON 纯净，stderr 给人看
        import sys as _sys
        # 尝试探测实际生效的 provider（onnxruntime session options）
        active = providers[0] if providers else "CPUExecutionProvider"
        _sys.stderr.write(
            f"[embedding] dense={DENSE_MODEL} sparse={SPARSE_MODEL} "
            f"provider={active} (dense_dim={DENSE_DIM})\n"
        )
        _sys.stderr.flush()
        if "DmlExecutionProvider" not in providers:
            _sys.stderr.write(
                "[embedding] ⚠ DirectML GPU 不可用，当前使用 CPU 推理（速度较慢）。\n"
                "            如需 GPU：装 onnxruntime-directml + VC++ ≥14.38 + 显卡驱动更新。\n"
            )
            _sys.stderr.flush()
    return _dense, _sparse

def get_client():
    return QdrantClient(path=QDRANT_PATH)

@contextmanager
def db_client():
    """QdrantClient 上下文管理器：用 with 语法自动 close()，避免 journal 残留。

    背景：QdrantClient 依赖 __del__ 自动关闭，但 Windows 上 __del__ 常因
    msvcrt 模块卸载顺序问题失败，导致 storage.sqlite 没正常关闭、
    journal 文件残留、回收站堆积。

    用法：
        with db_client() as client:
            client.upsert(...)
    """
    client = get_client()
    try:
        yield client
    finally:
        try:
            client.close()
        except Exception:
            pass  # __del__ 可能已触发，忽略二次关闭错误

def sqlite_connect(db_path=None):
    """SQLite 连接：启用 WAL 模式，减少 -journal 文件残留。

    WAL 模式用 -wal/-shm 替代 -journal，事务提交更稳定，
    即使进程异常退出也较少残留中间文件。
    """
    conn = sqlite3.connect(db_path or DB_PATH)
    conn.execute("PRAGMA journal_mode=WAL")
    return conn

# ---------------- Manifest（文件指纹清单）----------------
import hashlib, json, os, time

MANIFEST_PATH = str(KB_ROOT / "_meta" / "file_manifest.json")

def load_manifest():
    """加载 manifest，返回 {kb_id: {path, mtime, content_hash, chunk_count, indexed_at}}"""
    try:
        with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}

def save_manifest(manifest):
    """原子写入 manifest（先写临时文件再 rename，防写一半崩溃）"""
    import tempfile
    manifest_dir = os.path.dirname(MANIFEST_PATH)
    fd, tmp = tempfile.mkstemp(dir=manifest_dir, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2)
        os.replace(tmp, MANIFEST_PATH)
    except Exception:
        try: os.unlink(tmp)
        except OSError: pass
        raise

def file_content_hash(path):
    """计算文件正文（frontmatter 之后的 body）的 hash。
    只 hash body 不 hash frontmatter——改 YAML 关联字段不触发重建。"""
    import re
    txt = open(path, "r", encoding="utf-8", errors="replace").read()
    m = re.match(r'^---\n.*?\n---\n?(.*)$', txt, re.S)
    body = m.group(1) if m else txt
    return hashlib.md5(body.encode("utf-8")).hexdigest()

def file_mtime(path):
    """取文件 mtime（epoch 秒）"""
    return int(os.path.getmtime(path))


# ============================================================
# Markdown 格式规范化（normalize_markdown）
# 单点定义，三处复用：ingest_inbox 转换 / kb.py fix-format / kb.py audit 检测
# 级别：
#   minimal    → 仅 A1~A4（空行规范，最保守）
#   standard   → A 全档(A1~A10) + B1/B3/B5/B6（默认推荐）
#   aggressive → standard + 预留 B2/B4/B7（当前未实现，等同 standard）
# 永不包含 C 档（全角空格/中英文空格/标点统一等"内容编辑"）。
# 仅规范正文，不动 YAML frontmatter。
# ============================================================
import re as _re_nm

# B1：HTML 残留剥离白名单——这些标签保留（语义有用），其余裸 HTML 块按需清理
_HTML_KEEP = {"details", "summary", "sub", "sup", "br", "mark", "kbd"}
_FENCE_RE = _re_nm.compile(r'^(\s*)(```|~~~)')


def _split_frontmatter(text):
    """拆出 (frontmatter_block_with_delim, body)。无 frontmatter 时 fm 为 ''。"""
    m = _re_nm.match(r'^(---\n.*?\n---\n)(.*)$', text, _re_nm.S)
    if m:
        return m.group(1), m.group(2)
    return "", text


def _parse_yaml_fm(fm_block):
    """从含 --- 分隔符的 frontmatter 块中 yaml.safe_load 出 dict。
    v1.3.2：兼容 YAML 锚点/引用/引号/列表等标准语法。
    无 yaml 或解析失败时返回 None。"""
    if not fm_block or not _HAS_YAML:
        return None
    # 去掉首尾 --- 分隔符
    s = fm_block.strip()
    if s.startswith("---"):
        s = s[3:].strip()
    if s.endswith("---"):
        s = s[:-3].strip()
    if not s:
        return None
    try:
        data = _yaml.safe_load(s)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _check_b5_yaml(fm_block):
    """B5 YAML 必填字段校验（v1.3.2 改用 yaml.safe_load，更准确）。
    返回 violations list。优先 yaml 解析；无 yaml 时回退正则。"""
    violations = []
    required = ["id", "type", "title", "status", "created", "summary"]
    data = _parse_yaml_fm(fm_block)
    if data is not None:
        # yaml 解析成功：检查字段是否存在且非空
        for k in required:
            v = data.get(k)
            if v is None or (isinstance(v, str) and not v.strip()):
                violations.append({"rule": "B5_yaml", "field": k,
                                   "msg": f"frontmatter 缺字段或为空: {k}"})
    else:
        # 回退正则（无 yaml 或解析失败）
        for k in required:
            if not _re_nm.search(rf'^{k}:\s*\S', fm_block, _re_nm.M):
                violations.append({"rule": "B5_yaml", "field": k,
                                   "msg": f"frontmatter 缺字段或为空: {k}"})
    return violations


def _is_table_row(line):
    s = line.strip()
    return s.startswith("|") and s.count("|") >= 2


def _is_heading(line):
    return bool(_re_nm.match(r'^#{1,6}\s+\S', line))


def _is_list_item(line):
    return bool(_re_nm.match(r'^(\s*)([-*+]\s+|\d+[.)]\s+)\S', line))


def _is_hr(line):
    """水平分隔线（thematic break）：独立成行的 --- / *** / ___（3+）。
    注意与表格分隔行 |---| 区分（后者含 |）。"""
    s = line.strip()
    if "|" in s:
        return False
    return bool(_re_nm.match(r'^(\*\s*){3,}$|^(-\s*){3,}$|^(_\s*){3,}$', s))


def _is_blank(line):
    return line.strip() == ""


def _map_outside_fences(body, transform):
    """对 body 中所有"非代码围栏"区段应用 transform(text)->text；
    代码围栏（```/~~~）内的内容原样保留，避免 B1/B3 误改示例代码。"""
    lines = body.split("\n")
    out, buf = [], []
    in_fence = False

    def flush():
        if buf:
            out.append(transform("\n".join(buf)))
            buf.clear()

    for ln in lines:
        if _FENCE_RE.match(ln):
            flush()
            out.append(ln)
            in_fence = not in_fence
            continue
        if in_fence:
            out.append(ln)
        else:
            buf.append(ln)
    flush()
    return "\n".join(out)


def normalize_markdown(text, level="standard", file_dir=None):
    """规范化 Markdown 正文。

    返回 (normalized_text, violations)。
    - normalized_text：仅正文被规范化，YAML frontmatter 原样保留。
    - violations：list[dict]，仅 B5(YAML 校验) / B6(图片路径) 产生——"只报告不修改"。
    file_dir: pathlib.Path，用于 B6 检测图片相对路径是否存在；None 则跳过 B6。

    幂等：对已规范文本再次运行不产生变化。
    """
    if level not in ("minimal", "standard", "aggressive"):
        level = "standard"
    do_b = level in ("standard", "aggressive")  # B 档仅 standard+ 启用

    fm, body = _split_frontmatter(text)
    violations = []

    # ---- B5：YAML frontmatter 校验（只报告，不改）v1.3.2 改用 yaml.safe_load ----
    if do_b and fm:
        violations.extend(_check_b5_yaml(fm))

    # ---- B3：分隔符规范化（*** / ___ -> ---）----  仅作用于非围栏区段
    if do_b:
        body = _map_outside_fences(
            body, lambda t: _re_nm.sub(r'^[ \t]*(\*\*\*+|___+)[ \t]*$', '---', t, flags=_re_nm.M))

    # ---- B1：HTML 残留剥离（SVG/script/style + 噪音标签）----  仅作用于非围栏区段
    if do_b:
        def _strip_html(t):
            t = _re_nm.sub(r'<svg[^>]*>.*?</svg>', '', t, flags=_re_nm.S | _re_nm.I)
            t = _re_nm.sub(r'<(script|style)[^>]*>.*?</\1>', '', t, flags=_re_nm.S | _re_nm.I)
            t = _re_nm.sub(r'</?(?:symbol|defs|linearGradient|polygon|path|line|g)\b[^>]*>',
                           '', t, flags=_re_nm.I)
            return t
        body = _map_outside_fences(body, _strip_html)

    # ---- A 档：逐行重排空行（核心）----
    # 用"代码围栏感知"的状态机，围栏内的内容原样保留（不动表格/标题判断）
    raw_lines = body.split("\n")
    # A10：行尾空白裁剪——保留"恰好 2 个尾空格"（Markdown 硬换行 <br/>）
    fixed_lines = []
    in_fence = False
    for ln in raw_lines:
        if _FENCE_RE.match(ln):
            in_fence = not in_fence
            fixed_lines.append(ln.rstrip())
            continue
        if in_fence:
            fixed_lines.append(ln)  # 围栏内原样（含缩进/尾空格）
            continue
        # A10
        if ln.endswith("  ") and len(ln) - len(ln.rstrip()) == 2:
            fixed_lines.append(ln.rstrip() + "  ")
        else:
            fixed_lines.append(ln.rstrip())
    lines = fixed_lines

    # 在块边界插入空行（A1~A7）。重新做围栏感知遍历。
    out = []
    in_fence = False

    def prev_nonempty_exists():
        return len(out) > 0 and out[-1].strip() != ""

    i = 0
    n = len(lines)
    while i < n:
        ln = lines[i]
        is_fence = bool(_FENCE_RE.match(ln))

        if is_fence and not in_fence:
            # A5：代码块前空行
            if prev_nonempty_exists():
                out.append("")
            out.append(ln)
            in_fence = True
            i += 1
            continue
        if is_fence and in_fence:
            out.append(ln)
            in_fence = False
            # A6：代码块后空行（若后面紧跟非空行）
            if i + 1 < n and lines[i + 1].strip() != "":
                out.append("")
            i += 1
            continue
        if in_fence:
            out.append(ln)
            i += 1
            continue

        # 非围栏正文
        cur_table = _is_table_row(ln)
        cur_head = _is_heading(ln)
        cur_list = _is_list_item(ln)
        cur_hr = _is_hr(ln)
        prev = out[-1] if out else None
        prev_blank = (prev is None) or (prev.strip() == "")
        prev_table = (prev is not None) and _is_table_row(prev)
        prev_list = (prev is not None) and _is_list_item(prev)

        # A1：表格前空行（上一行是非空、非表格、非列表）
        if cur_table and not prev_blank and not prev_table and not prev_list:
            out.append("")
        # A3/A4：标题前空行（文件中部）
        if cur_head and not prev_blank:
            out.append("")
        # A7：列表前空行（上一行非空、非列表项）
        if cur_list and not prev_blank and not prev_list:
            out.append("")
        # HR 前空行（分隔线前若无空行，上一行会被误解析为 setext 标题）
        if cur_hr and not prev_blank:
            out.append("")

        out.append(ln)

        # A2：表格后空行（当前是表格行，下一行是非空且非表格行）
        if cur_table and i + 1 < n:
            nxt = lines[i + 1]
            if nxt.strip() != "" and not _is_table_row(nxt):
                out.append("")
        # A3：标题后空行（下一行非空）
        if cur_head and i + 1 < n and lines[i + 1].strip() != "":
            out.append("")
        # HR 后空行
        if cur_hr and i + 1 < n and lines[i + 1].strip() != "":
            out.append("")
        i += 1

    body = "\n".join(out)

    # ---- A8：连续空行压缩为 1 个 ----
    body = _re_nm.sub(r'\n{3,}', '\n\n', body)
    # ---- A9：文末单换行 ----
    body = body.rstrip("\n") + "\n"
    # 正文起始去除多余空行
    body = body.lstrip("\n")

    # ---- B6：图片相对路径检测（只报告）----
    if do_b and file_dir is not None:
        for mm in _re_nm.finditer(r'!\[[^\]]*\]\(([^)]+)\)', body):
            url = mm.group(1).strip().split()[0].strip('<>')
            if url.startswith(("http://", "https://", "data:")):
                continue
            try:
                if not (pathlib.Path(file_dir) / url).exists():
                    violations.append({"rule": "B6_image", "path": url, "msg": f"图片相对路径不存在: {url}"})
            except (OSError, ValueError):
                pass

    result = (fm + body) if fm else body
    return result, violations


def detect_format_violations(text, file_dir=None):
    """轻量格式违规检测：只判断是否需要规范化，不构造新文本（速度快，供 audit 使用）。

    返回 list[dict]：每项 {"rule": 规则ID, "msg": 描述, ...}。
    空列表表示格式合规。
    检测项：
      - table_no_blank_before/after：表格前后缺空行
      - heading_no_blank_before/after：标题前后缺空行
      - fence_no_blank_before/after：代码块前后缺空行
      - list_no_blank_before：列表前缺空行
      - hr_no_blank_before/after：水平分隔线前后缺空行
      - extra_blank_lines：连续3+空行
      - trailing_spaces_non_hardbreak：行尾多余空白（非2空格硬换行）
      - B5_yaml_missing_field：YAML 缺必填字段（若有 frontmatter）
      - B6_image_missing：图片相对路径不存在（需传 file_dir）
      - B3_non_dash_hr：*** / ___ 分隔符未规范
    """
    violations = []
    fm, body = _split_frontmatter(text)

    # B5 YAML 校验（v1.3.2：改用 yaml.safe_load，兼容锚点/引用，检测更准确）
    if fm:
        violations.extend(_check_b5_yaml(fm))

    lines = body.split("\n")
    n = len(lines)
    # 围栏感知遍历（与 normalize_markdown 同逻辑）
    in_fence = False
    # 预标记连续表格块的起止行，避免把分隔行/表格行单独判断
    is_table_line = [False] * n
    for i, ln in enumerate(lines):
        if _FENCE_RE.match(ln): in_fence = not in_fence; continue
        if in_fence: continue
        is_table_line[i] = _is_table_row(ln)
    # 找出连续表格块区间：[(start, end)]（闭区间，包含）
    table_blocks = []
    i = 0
    while i < n:
        if is_table_line[i]:
            s = i
            while i < n and is_table_line[i]:
                i += 1
            table_blocks.append((s, i - 1))
        else:
            i += 1
    in_fence = False
    for i, ln in enumerate(lines):
        if _FENCE_RE.match(ln):
            # 围栏行：进入/退出
            was_in = in_fence
            in_fence = not in_fence
            if was_in:
                # 刚退出围栏（闭合）→ 检查下一行
                if i + 1 < n and lines[i + 1].strip() != "":
                    violations.append({"rule": "fence_no_blank_after", "line": i + 1,
                                       "msg": f"代码块后缺空行（第 {i+1} 行）"})
            else:
                # 刚进入围栏（开启）→ 检查前一行
                if i > 0 and lines[i - 1].strip() != "":
                    violations.append({"rule": "fence_no_blank_before", "line": i + 1,
                                       "msg": f"代码块前缺空行（第 {i+1} 行）"})
            continue
        if in_fence:
            continue

        stripped = ln.strip()
        is_head = _is_heading(ln)
        is_list = _is_list_item(ln)
        is_hr_now = _is_hr(ln)
        in_table_block = is_table_line[i]
        prev_blank = (i == 0) or (lines[i - 1].strip() == "")
        next_blank = (i == n - 1) or (lines[i + 1].strip() == "")

        # 表格：只在"块首/块尾"判断空行，内部行不判断（避免分隔行误报）
        if in_table_block:
            is_tb_start = any(s == i for s, e in table_blocks)
            is_tb_end = any(e == i for s, e in table_blocks)
            if is_tb_start and not prev_blank:
                violations.append({"rule": "table_no_blank_before", "line": i + 1,
                                   "msg": f"表格前缺空行（第 {i+1} 行）"})
            if is_tb_end and not next_blank:
                violations.append({"rule": "table_no_blank_after", "line": i + 1,
                                   "msg": f"表格后缺空行（第 {i+1} 行）"})
        if is_head:
            if not prev_blank and i > 0:
                violations.append({"rule": "heading_no_blank_before", "line": i + 1,
                                   "msg": f"标题前缺空行（第 {i+1} 行）"})
            if not next_blank:
                violations.append({"rule": "heading_no_blank_after", "line": i + 1,
                                   "msg": f"标题后缺空行（第 {i+1} 行）"})
        if is_list and not prev_blank:
            # 列表项前一非空且不是列表项 → 缺空行
            if i > 0 and not _is_list_item(lines[i - 1]):
                violations.append({"rule": "list_no_blank_before", "line": i + 1,
                                   "msg": f"列表前缺空行（第 {i+1} 行）"})
        if is_hr_now:
            if not prev_blank:
                violations.append({"rule": "hr_no_blank_before", "line": i + 1,
                                   "msg": f"水平分隔线前缺空行（第 {i+1} 行）"})
            if not next_blank:
                violations.append({"rule": "hr_no_blank_after", "line": i + 1,
                                   "msg": f"水平分隔线后缺空行（第 {i+1} 行）"})
            # B3 非 --- 分隔符
            if not _re_nm.match(r'^(-\s*){3,}$', stripped):
                violations.append({"rule": "B3_non_dash_hr", "line": i + 1,
                                   "msg": f"分隔符非标准 ---（第 {i+1} 行）"})
        # A10 行尾空白（非恰好2空格硬换行）
        tail = len(ln) - len(ln.rstrip())
        if tail > 2:
            violations.append({"rule": "trailing_spaces_non_hardbreak", "line": i + 1,
                               "msg": f"行尾多余空白（{tail} 个空格，第 {i+1} 行）"})

    # A8 连续空行
    for i in range(n - 2):
        if lines[i].strip() == "" and lines[i+1].strip() == "" and lines[i+2].strip() == "":
            violations.append({"rule": "extra_blank_lines", "line": i + 1,
                               "msg": f"连续3+空行（从第 {i+1} 行起）"})
            break

    # B6 图片相对路径
    if file_dir is not None:
        for mm in _re_nm.finditer(r'!\[[^\]]*\]\(([^)]+)\)', body):
            url = mm.group(1).strip().split()[0].strip('<>')
            if url.startswith(("http://", "https://", "data:")):
                continue
            try:
                if not (pathlib.Path(file_dir) / url).exists():
                    violations.append({"rule": "B6_image_missing", "path": url,
                                       "msg": f"图片相对路径不存在: {url}"})
            except (OSError, ValueError):
                pass

    return violations


def embed_dense(texts):
    d, _ = get_models()
    return list(d.embed(texts))

def embed_sparse(texts):
    _, s = get_models()
    return list(s.embed(texts))
