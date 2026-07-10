"""kb_utils.py — 知识库工具公共函数和常量（从 kb.py 拆出）。

不直接作为命令入口，只被 kb_*.py 子模块导入。
"""
import sys, io, os, glob, sqlite3, pathlib, json, re, uuid, argparse, datetime
import yaml
from contextlib import contextmanager


def _ensure_utf8_stdio():
    """确保 stdout/stderr 为 utf-8 编码；幂等，可被多次 import 重复调用而不关闭底层 buffer。

    Python 3.7+ 支持 io.TextIOWrapper.reconfigure()，优先使用（不替换对象、不产生 GC 关闭流问题）。
    回退路径：仅当当前 stdout 不是 utf-8 时才新建 TextIOWrapper。
    """
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        if stream is None:
            continue
        # 已经是 utf-8（不管是原始还是被包过）就跳过
        try:
            enc = getattr(stream, "encoding", None)
            if enc and enc.lower() == "utf-8":
                continue
        except Exception:
            pass
        # 优先 reconfigure（不替换对象，最安全）
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
                continue
            except Exception:
                pass
        # 回退：包装 buffer；保留一个标记避免被 GC 时关闭底层流
        buf = getattr(stream, "buffer", None)
        if buf is not None:
            wrapper = io.TextIOWrapper(buf, encoding="utf-8", errors="replace",
                                       line_buffering=getattr(stream, "line_buffering", False))
            setattr(sys, stream_name, wrapper)


_ensure_utf8_stdio()
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from kb_common import get_client, db_client, sqlite_connect, get_models, KB_ROOT, DENSE_DIM
from kb_common import load_manifest, save_manifest, file_content_hash, file_mtime
from kb_common import normalize_markdown
from qdrant_client.models import (
    PointStruct, SparseVector, Prefetch, FusionQuery, Fusion,
    Filter, FieldCondition, MatchValue, FilterSelector,
)

DB = KB_ROOT / "_meta" / "logs.db"
KNOWLEDGE_DIR = KB_ROOT / "02-knowledge"
SOURCES_DIR = KB_ROOT / "01-sources"
NS = uuid.UUID("6ba7b810-9dad-11d1-80b4-00c04fd430c8")

_PROGRESS_ENABLED = True

# 辅助文件（巡检/索引时跳过）：README / INDEX / MOC / AGENTS 等治理文件，不进入向量库
_AUX_NAMES = {"readme.md", "index.md", "agents.md", "pending.md", "todo.md"}

# ---- finalize-check 相关常量 ----
# 必填字段（字段缺失或缺值会阻断定稿；基于存量50页采样100%覆盖的字段）
# 注意：
# 1. language/collected 是 Raw(01-sources) 页字段，知识页不需要；已移除（v1.4.3 修复）
# 2. confidence 是 quality 子字段（quality.confidence），不是顶层字段；已移除
# 3. 新增 aliases/verification_status/quality/originality 为必填（存量98%+覆盖，v1.3.x 规范定义）
FINALIZE_REQUIRED_FIELDS = [
    "id", "title", "type", "domain", "status", "summary",
    "created", "updated", "maturity", "source_refs",
    "upstream", "depends_on", "related",
    "aliases", "tags",
    "valid_until", "verification_status", "conflict_status",
    "quality", "originality",
]
# 可为空的字段（列入 REQUIRED 但允许空值/空列表）
# - 血缘三字段根节点可空（lineage-rules §2.1 例外），由 c6 规则单独判定
# - valid_until/conflict_status/verification_status 语义允许 null/pending/none
# - aliases 允许空列表（部分简单页无别名）
# - tags 允许空列表（不强制）
FINALIZE_NULLABLE_FIELDS = {
    "upstream", "depends_on", "related", "aliases", "tags",
    "valid_until", "conflict_status", "verification_status",
}

# 新版 type 体系（与 writing-rules.md §2 严格对齐，v1.4.3 修正）
# 分节匹配采用"子串包含"：required 所有关键子串必须命中；mandatory 列表中任一子串命中即通过
# （例："类比" 可匹配 "类比/举例"、"类比举例"；"步骤" 可匹配 "操作步骤"、"关键步骤"）
FINALIZE_SECTION_REQ = {
    # ---- 现行 8 种 type（writing-rules §2 正式定义）----
    "concept": {
        "required": ["定义"],
        "mandatory": ["类比", "举例"],
    },
    "method": {
        "required": ["步骤概述"],
        "mandatory": ["操作步骤", "步骤", "类比", "举例"],
    },
    "model": {
        "required": ["模型概述"],
        "mandatory": ["核心要素", "关系说明", "类比", "举例"],
    },
    "case": {
        "required": ["案例背景", "背景"],
        "mandatory": ["关键决策", "类比", "举例"],
    },
    "issue": {
        "required": ["问题描述"],
        "mandatory": ["根因分析"],
        # issue 类按 writing-rules §2 不强制类比/举例
    },
    "claim": {
        "required": ["核心主张"],
        "mandatory": ["支持论据", "类比", "举例"],
    },
    "entity": {
        "required": ["定义"],
        "mandatory": ["关键属性", "类比", "举例"],
    },
    "tool": {
        "required": ["功能概述"],
        "mandatory": ["核心功能", "类比", "举例"],
    },
    # ---- 特殊 type（治理/导航页）----
    "moc": {
        "required": [],
        "mandatory": [],
    },
    "source": {
        "required": ["原文"],
        "mandatory": [],
    },
    # ---- 历史兼容（旧版 type，存量页仍可 finalize，但给出迁移警告）----
    "howto": {
        "required": ["场景", "步骤"],
        "mandatory": [],
        "_deprecated": "建议迁移为 method",
    },
    "principle": {
        "required": ["原理", "应用"],
        "mandatory": [],
        "_deprecated": "建议迁移为 claim 或 method",
    },
    "pitfall": {
        "required": ["现象", "原因", "规避"],
        "mandatory": [],
        "_deprecated": "建议迁移为 issue",
    },
}

# 已废弃的旧版 type 集合（finalize-check 时给警告但不阻断）
FINALIZE_DEPRECATED_TYPES = {"howto", "principle", "pitfall"}

# __all__：控制 from kb_utils import * 导出的符号；下划线开头的内部工具必须显式列出
# （Python 默认 import * 不导出下划线开头名字，但子模块需要复用 _split_frontmatter/_yaml_safe_load 等工具）
__all__ = [
    # 模块级常量
    "DB", "KNOWLEDGE_DIR", "SOURCES_DIR", "NS", "_PROGRESS_ENABLED",
    "_AUX_NAMES",
    "FINALIZE_REQUIRED_FIELDS", "FINALIZE_NULLABLE_FIELDS", "FINALIZE_SECTION_REQ",
    "FINALIZE_DEPRECATED_TYPES",
    # 内部工具函数（下划线开头，默认不被 import * 导出，这里显式列出供子模块复用）
    "_log", "_log_many", "_point_id", "_progress", "_format_eta",
    "_is_aux_file", "_split_frontmatter", "_yaml_safe_load", "_as_list", "_as_str",
    "_embed_store", "_embed_query", "_embed_store_batched", "_auto_metadata",
    "_delete_by_kbid", "_build_filter", "_index_files", "_batch_core",
    "_detect_changes", "_resume_set", "_batch_with_manifest", "_parse_id_domain_only",
    "_ensure_utf8_stdio",
    # 公共函数（无前缀）
    "parse_md", "chunk_body",
    # 从 kb_common 直接导入的符号（kb_utils 作为中转出口，供子模块 from kb_utils import * 一并拿到）
    "get_client", "db_client", "sqlite_connect", "get_models", "KB_ROOT", "DENSE_DIM",
    "load_manifest", "save_manifest", "file_content_hash", "file_mtime", "normalize_markdown",
    # qdrant_client.models 引入的符号（同上，作为中转出口）
    "PointStruct", "SparseVector", "Prefetch", "FusionQuery", "Fusion",
    "Filter", "FieldCondition", "MatchValue", "FilterSelector",
]

def _log(operation_type, target_id, status, details=None, vector_sync="synced"):
    conn = sqlite_connect(DB)
    conn.execute(
        "INSERT INTO log_entries(operation_type,target_id,status,details,vector_sync_status) VALUES(?,?,?,?,?)",
        (operation_type, target_id, status, json.dumps(details, ensure_ascii=False) if details else None, vector_sync),
    )
    conn.commit(); conn.close()

def _log_many(rows):
    """批量写日志：rows=[(op,target,status,details_dict,vsync), ...]，单次连接事务提交。"""
    if not rows:
        return
    conn = sqlite_connect(DB)
    conn.executemany(
        "INSERT INTO log_entries(operation_type,target_id,status,details,vector_sync_status) VALUES(?,?,?,?,?)",
        [(op, tid, st, json.dumps(d, ensure_ascii=False) if d else None, vs) for (op, tid, st, d, vs) in rows],
    )
    conn.commit(); conn.close()

def _point_id(kb_id, idx):
    return str(uuid.uuid5(NS, f"{kb_id}#{idx}"))

def _progress(msg):
    """stderr 进度输出（可被 --quiet 关闭）"""
    if not _PROGRESS_ENABLED:
        return
    sys.stderr.write(msg + "\n")
    sys.stderr.flush()

def _format_eta(seconds):
    if seconds is None or seconds < 0:
        return "?"
    seconds = int(seconds)
    m, s = divmod(seconds, 60); h, m = divmod(m, 60)
    if h: return f"{h}h{m:02d}m"
    if m: return f"{m}m{s:02d}s"
    return f"{s}s"

def _is_aux_file(path):
    name = pathlib.Path(path).name.lower()
    if name in _AUX_NAMES:
        return True
    if name.endswith(" moc.md") or name.endswith("_moc.md"):
        return True
    return False

def _split_frontmatter(txt):
    """分离 --- 包裹的 YAML frontmatter 与正文。返回 (fm_str_or_None, body_str)。"""
    if not txt.startswith("---\n"):
        return None, txt
    end = txt.find("\n---\n", 4)
    if end < 0:
        # 容错：末尾可能无换行
        if txt.endswith("\n---"):
            return txt[4:-4], ""
        return None, txt
    return txt[4:end], txt[end+5:]  # 跳过 "\n---\n"

def _yaml_safe_load(fm_str, path_for_err=None):
    """安全加载 YAML，失败返回 None（不抛异常中断批处理）。兼容锚点/引用。"""
    try:
        data = yaml.safe_load(fm_str)
        return data if isinstance(data, dict) else None
    except yaml.YAMLError as e:
        _progress(f"[warn] YAML 解析失败 {path_for_err or ''}: {e}")
        return None

def _as_list(v):
    """把 YAML 字段标准化为 list（None→空列表，字符串→单元素列表，其他→list）。"""
    if v is None:
        return []
    if isinstance(v, list):
        return v
    if isinstance(v, str):
        # 容忍 "a,b,c" 或 "a; b; c" 的逗号/分号分隔写法
        if "," in v or ";" in v:
            return [x.strip() for x in re.split(r'[,;]\s*', v) if x.strip()]
        return [v] if v.strip() else []
    return list(v)

def _as_str(v):
    """字段强制转字符串。"""
    if v is None: return ""
    if isinstance(v, bool): return "true" if v else "false"
    return str(v).strip()

def parse_md(path):
    """解析 md：YAML frontmatter + 正文（v1.3.2 改用 yaml.safe_load，兼容 YAML 锚点/引用/引号/列表）。
    返回 meta dict（含 body/chunk 所需字段）；失败返回 None。"""
    try:
        txt = pathlib.Path(path).read_text(encoding='utf-8')
    except OSError:
        return None
    fm_str, body = _split_frontmatter(txt)
    if fm_str is None:
        return None
    data = _yaml_safe_load(fm_str, path_for_err=str(path))
    if data is None:
        return None

    # 统计各关联字段的元素个数（供 audit 使用）
    n_up = len(_as_list(data.get("upstream")))
    n_dep = len(_as_list(data.get("depends_on")))
    n_rel = len(_as_list(data.get("related")))
    n_src = len(_as_list(data.get("source_refs")))

    title_m = re.search(r'^#\s+(.*)$', body, re.M)
    title = _as_str(data.get("title")) or (title_m.group(1).strip() if title_m
                                            else pathlib.Path(path).stem)
    return {
        "id": _as_str(data.get("id")),
        "type": _as_str(data.get("type")),
        "domain": _as_str(data.get("domain")),
        "status": _as_str(data.get("status")),
        "maturity": _as_str(data.get("maturity")),
        "summary": _as_str(data.get("summary")),
        "valid_until": _as_str(data.get("valid_until")),
        "conflict_status": _as_str(data.get("conflict_status")),
        "collected": _as_str(data.get("collected")),
        "language": _as_str(data.get("language")),
        "source_url": _as_str(data.get("source_url")),
        "source_type": _as_str(data.get("source_type")),
        "n_upstream": n_up, "n_depends_on": n_dep,
        "n_related": n_rel, "n_source_refs": n_src,
        "title": title,
        "body": body.strip(),
        "path": str(path),
    }

def chunk_body(meta):
    """按 ## 小节切 chunk；chunk0 = 标题+摘要（概览）。返回 [(idx, section, text)]。"""
    chunks = []
    # chunk0：概览
    chunks.append((0, "概览", f"{meta['title']}。{meta['summary']}".strip("。")))
    # 按 ## 切（# 一级标题忽略，从 ## 开始）
    parts = re.split(r'^(##\s+.*)$', meta["body"], flags=re.M)
    # parts: [前导, '## A', 'A正文', '## B', 'B正文', ...]
    idx = 1
    i = 1
    while i < len(parts):
        heading = parts[i].lstrip('#').strip()
        content = parts[i + 1].strip() if i + 1 < len(parts) else ""
        if content:
            chunks.append((idx, heading, f"{heading}。{content}"))
            idx += 1
        i += 2
    return chunks

def _embed_store(texts, batch_size=16):
    """存储用：dense 加 passage: 前缀。batch_size 控制 fastembed 内部 mini-batch（默认 16，稳定）。"""
    d, s = get_models()
    dvecs = list(d.embed([f"passage: {t}" for t in texts], batch_size=batch_size))
    svecs = list(s.embed(texts, batch_size=batch_size))
    return dvecs, svecs

def _embed_query(text):
    d, s = get_models()
    dv = list(d.embed([f"query: {text}"]))[0]
    sv = list(s.embed([text]))[0]
    return dv, sv

def _embed_store_batched(texts, batch_size=16):
    """批量存储 embedding：dense 加 passage: 前缀，fastembed 内部按 batch_size 并行。默认 16（稳定）。"""
    d, s = get_models()
    dvecs = list(d.embed([f"passage: {t}" for t in texts], batch_size=batch_size))
    svecs = list(s.embed(texts, batch_size=batch_size))
    return dvecs, svecs

def _auto_metadata(meta):
    """元数据自动补全（不依赖 LLM）：collected/language/source_url 等可自动字段。
    仅在缺失时填充，不覆盖已有值；返回补全的字段名列表。"""
    import datetime as _dt
    filled = []
    path = pathlib.Path(meta.get("path", ""))
    # collected：缺失则用文件修改时间
    if not meta.get("collected") and path.exists():
        ts = _dt.datetime.fromtimestamp(path.stat().st_mtime)
        meta["collected"] = ts.replace(microsecond=0).isoformat()
        filled.append("collected")
    # language：缺失则按中英文字符占比粗判（零依赖）
    if not meta.get("language"):
        body = meta.get("body", "")
        han = sum(1 for c in body if '\u4e00' <= c <= '\u9fff')
        meta["language"] = "zh" if han >= max(20, len(body) * 0.1) else "en"
        filled.append("language")
    return filled

def _delete_by_kbid(client, collection, kb_id):
    client.delete(
        collection_name=collection,
        points_selector=FilterSelector(filter=Filter(
            must=[FieldCondition(key="kb_id", match=MatchValue(value=kb_id))])),
    )

def _build_filter(status=None, type_=None, domain=None):
    must = []
    if status:
        must.append(FieldCondition(key="status", match=MatchValue(value=status)))
    if type_:
        must.append(FieldCondition(key="type", match=MatchValue(value=type_)))
    if domain:
        must.append(FieldCondition(key="domain", match=MatchValue(value=domain)))
    return Filter(must=must) if must else None

def _index_files(client, files, collection="knowledge_vectors", payload_fn=None, progress_label="index"):
    """向量化一批 md 文件（逐文件流式处理，单文件级 upsert，内存稳定）。

    参数：
      client: QdrantClient
      files: md 文件路径列表
      collection: 目标 collection 名
      payload_fn(meta, idx, section) -> dict：自定义 payload（sources 用）；None 用默认 knowledge payload
      progress_label: stderr 进度标签

    返回 (indexed_list, total_chunks)
    """
    import time as _t
    total_chunks = 0
    indexed = []
    failures = []
    n = len(files)
    t0 = _t.time()
    for i, f in enumerate(files, 1):
        try:
            meta = parse_md(f)
            if not meta or not meta.get("id"):
                _progress(f"[{progress_label}] {i}/{n} 跳过（无 YAML/id）：{pathlib.Path(f).name}")
                failures.append({"file": f, "error": "无 YAML frontmatter 或无 id 字段（需修复 frontmatter 后重跑）"})
                continue
            # sources 可能缺 maturity/conflict_status 等字段，给默认
            if payload_fn is None:
                def _default_payload(m, idx, sec):
                    return {"kb_id": m["id"], "type": m["type"], "domain": m["domain"],
                            "status": m["status"], "maturity": m.get("maturity", ""),
                            "title": m["title"], "summary": m["summary"],
                            "valid_until": m.get("valid_until", ""),
                            "conflict_status": m.get("conflict_status", ""),
                            "chunk_idx": idx, "section": sec, "path": m["path"]}
                pfn = _default_payload
            else:
                pfn = payload_fn
            chunks = chunk_body(meta)
            texts = [c[2] for c in chunks]
            dvecs, svecs = _embed_store(texts)
            points = []
            for (idx, section, _), dv, sv in zip(chunks, dvecs, svecs):
                dvl = dv.tolist()
                assert len(dvl) == DENSE_DIM
                points.append(PointStruct(
                    id=_point_id(meta["id"], idx),
                    vector={"dense": dvl, "sparse": SparseVector(indices=sv.indices.tolist(), values=sv.values.tolist())},
                    payload=pfn(meta, idx, section),
                ))
            _delete_by_kbid(client, collection, meta["id"])  # 幂等：先删旧 chunk
            client.upsert(collection_name=collection, points=points)
            _log(progress_label, meta["id"], "success", {"chunks": len(points)})
            total_chunks += len(points)
            indexed.append({"kb_id": meta["id"], "chunks": len(points)})
        except Exception as e:
            failures.append({"file": f, "error": str(e)})
            _progress(f"[{progress_label}] {i}/{n} ❌ 失败：{pathlib.Path(f).name}: {e}")
        # 每 10 个文件打印进度，或最后一个文件
        if i % 10 == 0 or i == n:
            elapsed = _t.time() - t0
            rate = i / elapsed if elapsed > 0 else 0
            eta = (n - i) / rate if rate > 0 else 0
            _progress(f"[{progress_label}] {i}/{n} ok={len(indexed)} failed={len(failures)} "
                      f"chunks={total_chunks} elapsed={_format_eta(elapsed)} eta={_format_eta(eta)}")
    return indexed, total_chunks, failures

def _batch_core(client, collection, files, payload_fn, op_name, embedding_batch_size, resume_done,
                pipeline_batch=256, progress=True):
    """批处理核心（流式，内存稳定）：按 pipeline_batch 分组处理，每组 embed→upsert→释放。

    - 流式处理：按 N chunks 一组 pipeline_batch（默认256），组内 embed+upsert+log 完释放，不攒全量
    - 按 kb_id 幂等（每组成 PointStruct 时先删旧 chunk）
    - OOM 自动降级：第一次 numpy MemoryError/onnxruntime 失败 → pipeline_batch 减半重试
    - 断点续传：resume_done 中的 kb_id 跳过
    - stderr 进度输出（可被 --quiet 关闭）

    返回 (ok_ids, skipped_ids, failed, total_chunks)。
    """
    import time as _t

    ok_ids, skipped, failed = [], [], []
    total_chunks = 0

    # 1) 先扫描所有文件，解析 meta + chunk，但不 embed；按文件顺序累积 chunk 直到达到 pipeline_batch
    #    这样既保证"按 kb_id 幂等"（一个文件的所有 chunk 同批 upsert），又不把全量 text 放内存
    pending_chunks = []   # [(kb_id, idx, section, text, meta)]
    pending_by_kbid = {}  # kb_id -> chunks list（保证同 kb_id 的 chunk 在同一批）

    def _flush_pipeline(pipe_batch, attempt=1):
        """embed + upsert 一批 chunks（按 kb_id 归组后幂等写）。OOM 时自动减半重试。"""
        nonlocal total_chunks
        if not pipe_batch:
            return 0
        texts = [c[3] for c in pipe_batch]
        try:
            dvecs, svecs = _embed_store_batched(texts, batch_size=embedding_batch_size)
        except (MemoryError, Exception) as e:
            # OOM / onnxruntime 失败 → 若批次>1 且 attempt≤4，拆半重试
            msg = str(e).lower()
            is_oom = isinstance(e, MemoryError) or ("memory" in msg) or ("alloc" in msg)
            if is_oom and len(pipe_batch) > 1 and attempt <= 4:
                half = len(pipe_batch) // 2
                _progress(f"[{op_name}] ⚠ 内存不足（batch={len(pipe_batch)}），降级为 {half} 重试…")
                done_a = _flush_pipeline(pipe_batch[:half], attempt + 1)
                done_b = _flush_pipeline(pipe_batch[half:], attempt + 1)
                return done_a + done_b
            raise
        # 归组
        pts_by_kb = {}
        for (kb_id, idx, section, _t, meta), dv, sv in zip(pipe_batch, dvecs, svecs):
            pts_by_kb.setdefault(kb_id, []).append(PointStruct(
                id=_point_id(kb_id, idx),
                vector={"dense": dv.tolist(),
                        "sparse": SparseVector(indices=sv.indices.tolist(), values=sv.values.tolist())},
                payload=payload_fn(meta, idx, section)))
        # 幂等删旧 + upsert + 日志
        log_rows, all_points = [], []
        written = 0
        for kb_id, pts in pts_by_kb.items():
            try:
                _delete_by_kbid(client, collection, kb_id)
                all_points.extend(pts)
                ok_ids.append(kb_id)
                log_rows.append((op_name, kb_id, "success", {"chunks": len(pts)}, "synced"))
                written += len(pts)
            except Exception as e:
                failed.append({"kb_id": kb_id, "error": f"upsert: {e}"})
        if all_points:
            client.upsert(collection_name=collection, points=all_points)
        _log_many(log_rows)
        total_chunks += written
        return written

    t0 = _t.time()
    total_files = len(files)
    chunks_in_pipe = 0
    file_idx = 0
    for f in files:
        file_idx += 1
        try:
            meta = parse_md(f)
        except Exception as e:
            failed.append({"file": str(f), "error": f"parse: {e}"}); continue
        if not meta or not meta["id"]:
            failed.append({"file": str(f), "error": "无 YAML frontmatter 或无 id 字段（需修复 frontmatter 后重跑）"}); continue
        if meta["id"] in resume_done:
            skipped.append(meta["id"]); continue
        _auto_metadata(meta)
        chunks = chunk_body(meta)
        # 单个文件的 chunk 加入 pipeline（同一文件的 chunk 必须同批 upsert 以保证幂等删除旧的）
        file_chunks = [(meta["id"], idx, section, text, meta) for (idx, section, text) in chunks]
        # 如果单文件 chunks 超 pipeline_batch，按 chunk 数截断 pipeline 前 flush
        if chunks_in_pipe + len(file_chunks) > pipeline_batch and pending_chunks:
            _flush_pipeline(pending_chunks)
            pending_chunks = []
            chunks_in_pipe = 0
        pending_chunks.extend(file_chunks)
        chunks_in_pipe += len(file_chunks)
        if chunks_in_pipe >= pipeline_batch:
            _flush_pipeline(pending_chunks)
            pending_chunks = []
            chunks_in_pipe = 0
        # 进度：每 5 文件 / 最后
        if progress and (file_idx % 5 == 0 or file_idx == total_files):
            elapsed = _t.time() - t0
            _progress(f"[{op_name}] {file_idx}/{total_files} ok={len(ok_ids)} failed={len(failed)} "
                      f"chunks={total_chunks} elapsed={_format_eta(elapsed)} pipeline={pipeline_batch}")
    # flush 剩余
    if pending_chunks:
        _flush_pipeline(pending_chunks)

    elapsed = round(_t.time() - t0, 1)
    if progress:
        _progress(f"[{op_name}] 完成：processed={len(ok_ids)} failed={len(failed)} "
                  f"chunks={total_chunks} elapsed={_format_eta(int(elapsed))}")
    return ok_ids, skipped, failed, total_chunks

def _detect_changes(files, manifest):
    """两级增量检测（v1.3.1 优化：快筛漏斗，逐层收紧，避免对未变文件读内容）。

    顺序：os.stat(mtime) 快筛 → mtime 变了才读文件算 hash → hash 变了才进 to_rebuild。
    对 99% 未变更文件：只做一次 os.stat（<0.1ms/文件），完全不 read_text/parse/hash。

    manifest 按 path 反向索引（兼容旧 manifest 自动建），解决原实现"必须 parse_md 拿 id 才能查 manifest"
    导致所有文件都要 parse 的性能浪费。

    返回 (to_index, to_rebuild, unchanged, deleted)
    - to_index:   新文件（manifest 里没此 path）
    - to_rebuild: 内容变更文件（hash 变了）
    - unchanged:  未变更（跳过，不读文件）
    - deleted:    孤儿 kb_id（manifest 有但当前文件不存在）
    """
    to_index, to_rebuild, unchanged, deleted = [], [], [], []

    # 1) 建 path→(kid, entry) 反向索引（兼容旧 manifest 无 path 索引的情况）
    path_index = {}
    for kid, entry in manifest.items():
        p = entry.get("path")
        if p:
            try:
                path_index[os.path.normcase(os.path.normpath(p))] = (kid, entry)
            except Exception:
                pass

    # 2) 遍历当前文件：os.stat mtime 快筛
    current_paths = set()
    for f in files:
        sf = str(f)
        try:
            nf = os.path.normcase(os.path.normpath(sf))
        except Exception:
            nf = sf
        current_paths.add(nf)

        try:
            mt = file_mtime(f)
        except OSError:
            to_rebuild.append(sf)
            continue

        hit = path_index.get(nf)
        if hit is None:
            to_index.append(sf)
            continue

        _kid, entry = hit
        if entry.get("mtime") == mt:
            # mtime 一致，不读文件、不算 hash、不 parse（核心性能优化点）
            unchanged.append(sf)
            continue

        # mtime 变了：读文件算 hash 确认
        try:
            cur_hash = file_content_hash(f)
        except OSError:
            to_rebuild.append(sf)
            continue
        if cur_hash != entry.get("content_hash"):
            to_rebuild.append(sf)
        else:
            unchanged.append(sf)

    # 3) 孤儿检测：manifest 有 path 但当前文件集合里没有 → deleted
    for nf, (kid, _entry) in path_index.items():
        if nf not in current_paths:
            deleted.append(kid)
    return to_index, to_rebuild, unchanged, deleted

def _resume_set(args, op_name):
    """断点续传：从 log_entries 读取已成功处理的 kb_id 集合。"""
    if not getattr(args, "resume", False):
        return set()
    conn = sqlite_connect(DB)
    rows = conn.execute(
        "SELECT DISTINCT target_id FROM log_entries WHERE operation_type=? AND status='success'",
        (op_name,)).fetchall()
    conn.close()
    return {r[0] for r in rows}

def _batch_with_manifest(client, collection, files, payload_fn, op_name,
                         embedding_batch_size, resume_done, args,
                         pipeline_batch=256, progress=True):
    """批量向量化 + manifest 增量检测。
    --force: 全量重建（不看 manifest）
    --incremental（默认）: mtime+hash 检测，只处理新增+变更
    --resume: 从待处理列表中再排除 log_entries 已成功的
    --pipeline-batch: 流式 pipeline 大小（默认256）
    --quiet: 关闭 stderr 进度
    返回 JSON 输出 dict。"""
    import time as _time
    manifest = load_manifest()
    force = getattr(args, "force", False)

    if force:
        to_process = files
        skipped_unchanged = 0
        deleted_ids = []
    else:
        to_index, to_rebuild, unchanged, deleted_ids = _detect_changes(files, manifest)
        to_process = to_index + to_rebuild
        skipped_unchanged = len(unchanged)

    # --resume：从待处理列表中排除已成功的
    if resume_done:
        filtered = []
        for f in to_process:
            meta = parse_md(f)
            if meta and meta["id"] in resume_done:
                continue
            filtered.append(f)
        skipped_resume = len(to_process) - len(filtered)
        to_process = filtered
    else:
        skipped_resume = 0

    t0 = _time.time()
    ok, skipped, failed, total_chunks = _batch_core(
        client, collection, to_process, payload_fn, op_name,
        embedding_batch_size, set(),  # resume 已在外面处理
        pipeline_batch=pipeline_batch, progress=progress)
    elapsed = round(_time.time() - t0, 1)

    # 更新 manifest：为成功处理的文件更新指纹（流式过程已处理，这里单遍扫 to_process 取 kb_id→file）
    file_by_kbid = {}
    for f in to_process:
        try:
            m = parse_md(f)
            if m and m.get("id"):
                file_by_kbid[m["id"]] = f
        except Exception:
            pass
    for kid in ok:
        f = file_by_kbid.get(kid)
        if not f:
            continue
        try:
            manifest[kid] = {
                "path": str(f),
                "mtime": file_mtime(f),
                "content_hash": file_content_hash(f),
                "indexed_at": _time.strftime("%Y-%m-%dT%H:%M:%S"),
            }
        except Exception:
            pass
    save_manifest(manifest)

    return {
        "files_found": len(files), "to_process": len(to_process),
        "skipped_unchanged": skipped_unchanged, "skipped_resume": skipped_resume,
        "processed": len(ok), "failed": failed, "total_chunks": total_chunks,
        "orphan_in_manifest": deleted_ids if deleted_ids else [],
        "elapsed_sec": elapsed,
        "collection_count": client.count(collection_name=collection).count,
    }

def _parse_id_domain_only(path):
    """轻量解析：只取 id 和 domain（v1.3.3：check-ids 不需要完整 parse_md 全部字段）。
    比 parse_md 快（只 yaml.safe_load 取 2 个字段，不算 n_upstream 等）。"""
    try:
        txt = pathlib.Path(path).read_text(encoding='utf-8')
    except OSError:
        return None
    fm_str, _ = _split_frontmatter(txt)
    if fm_str is None:
        return None
    data = _yaml_safe_load(fm_str, path_for_err=str(path))
    if data is None:
        return None
    return {"id": _as_str(data.get("id")), "domain": _as_str(data.get("domain"))}

