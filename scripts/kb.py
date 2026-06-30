"""kb.py — 知识库向量索引操作工具（对齐工程顶层架构的工作流）

定位（问题1=A）：只管【向量索引 + SQLite日志】，不创建/移动 md 文件；
            文件读写由 SOLO 文件系统 MCP 负责，本工具按需读取 md 来向量化。

chunk 策略（问题2=B）：知识页正文按 `## 小节` 切 chunk，每节一个向量点；
            额外生成一个 chunk0=标题+摘要（概览向量）。

幂等（架构要求"知识页更新→更新向量"）：按 kb_id 先删旧 chunk 再 upsert，避免重复。

子命令（问题3=B，8个全做）：
  search          混合检索（RRF），写 search_log         —— 检索对话/生成报告
  index           向量化知识页并入 knowledge_vectors     —— 提纯/更新
  dedup           入库查重：返回相似知识页               —— 提纯（查重）
  archive         删 knowledge 正文向量 → 写 archive_metadata —— 归档
  restore         archive_metadata → 重建 knowledge 向量  —— 恢复
  ingest-source   向量化 Raw 入 sources_vectors           —— 清洗入库
  audit           一致性检查 + metadata 过滤候选          —— 巡检
  status          各 collection 点数 + 健康度             —— 通用

所有写操作均写 SQLite 日志（架构："不能只写文件不写记忆"）。
"""
import sys, io, os, glob, sqlite3, pathlib, json, re, uuid, argparse, datetime
from contextlib import contextmanager

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from kb_common import get_client, db_client, sqlite_connect, get_models, KB_ROOT, DENSE_DIM
from kb_common import load_manifest, save_manifest, file_content_hash, file_mtime
from qdrant_client.models import (
    PointStruct, SparseVector, Prefetch, FusionQuery, Fusion,
    Filter, FieldCondition, MatchValue, FilterSelector,
)

DB = KB_ROOT / "_meta" / "logs.db"
KNOWLEDGE_DIR = KB_ROOT / "02-knowledge"
NS = uuid.UUID("6ba7b810-9dad-11d1-80b4-00c04fd430c8")  # 固定命名空间，保证 id 可复现


# ---------------- 基础工具 ----------------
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


# 非内容辅助文件（不参与向量化）：README、INDEX、MOC、模板等
_AUX_NAMES = {"readme.md", "index.md"}

def _is_aux_file(path):
    name = pathlib.Path(path).name.lower()
    if name in _AUX_NAMES:
        return True
    if name.endswith(" moc.md") or name.endswith("_moc.md"):
        return True
    return False


def parse_md(path):
    """解析 md：YAML frontmatter + 正文。返回 meta dict（含 body）。"""
    txt = pathlib.Path(path).read_text(encoding='utf-8')
    m = re.match(r'^---\n(.*?)\n---\n(.*)$', txt, re.S)
    if not m:
        return None
    fm, body = m.group(1), m.group(2)

    def field(k):
        mm = re.search(rf'^{k}:\s*"?(.*?)"?\s*$', fm, re.M)
        return mm.group(1).strip() if mm else ""

    def list_field(k):
        """解析列表字段元素个数：支持 'k: []' / 'k: [a,b]' / 多行 '- item'。"""
        if re.search(rf'^{k}:\s*\[\s*\]\s*$', fm, re.M):
            return 0
        mm = re.search(rf'^{k}:\s*\[(.+?)\]\s*$', fm, re.M)
        if mm:
            return len([x for x in mm.group(1).split(',') if x.strip()])
        mm = re.search(rf'^{k}:\s*$\n((?:[ \t]+-[ \t]*.+\n?)+)', fm, re.M)
        if mm:
            return len(re.findall(r'^[ \t]+-[ \t]*\S', mm.group(1), re.M))
        return 0

    title_m = re.search(r'^#\s+(.*)$', body, re.M)
    return {
        "id": field("id"), "type": field("type"), "domain": field("domain"),
        "status": field("status"), "maturity": field("maturity"),
        "summary": field("summary"), "valid_until": field("valid_until"),
        "conflict_status": field("conflict_status"),
        "collected": field("collected"), "language": field("language"),
        "source_url": field("source_url"), "source_type": field("source_type"),
        "n_upstream": list_field("upstream"), "n_depends_on": list_field("depends_on"),
        "n_related": list_field("related"), "n_source_refs": list_field("source_refs"),
        "title": title_m.group(1).strip() if title_m else (field("id") or pathlib.Path(path).stem),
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


def _embed_store(texts):
    """存储用：dense 加 passage: 前缀。"""
    d, s = get_models()
    dvecs = list(d.embed([f"passage: {t}" for t in texts]))
    svecs = list(s.embed(texts))
    return dvecs, svecs


def _embed_query(text):
    d, s = get_models()
    dv = list(d.embed([f"query: {text}"]))[0]
    sv = list(s.embed([text]))[0]
    return dv, sv


def _embed_store_batched(texts, batch_size=64):
    """批量存储 embedding：dense 加 passage: 前缀，fastembed 内部按 batch_size 并行。"""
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


# ---------------- 子命令实现 ----------------
def _index_files(client, files):
    """向量化一批知识页 → knowledge_vectors（按 kb_id 幂等，按##分chunk）。返回 (indexed, total)。"""
    total_chunks = 0
    indexed = []
    for f in files:
        meta = parse_md(f)
        if not meta or not meta["id"]:
            print(f"  跳过（无YAML或无id）：{f}", file=sys.stderr); continue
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
                payload={"kb_id": meta["id"], "type": meta["type"], "domain": meta["domain"],
                         "status": meta["status"], "maturity": meta["maturity"],
                         "title": meta["title"], "summary": meta["summary"],
                         "valid_until": meta["valid_until"], "conflict_status": meta["conflict_status"],
                         "chunk_idx": idx, "section": section, "path": meta["path"]},
            ))
        _delete_by_kbid(client, "knowledge_vectors", meta["id"])  # 幂等：先删旧chunk
        client.upsert(collection_name="knowledge_vectors", points=points)
        _log("index_vector", meta["id"], "success", {"chunks": len(points)})
        total_chunks += len(points)
        indexed.append({"kb_id": meta["id"], "chunks": len(points)})
    return indexed, total_chunks


def cmd_index(args):
    """向量化知识页 → knowledge_vectors（按 kb_id 幂等 upsert，按##分chunk）。"""
    with db_client() as client:
        files = []
        if args.all:
            files = glob.glob(str(KNOWLEDGE_DIR / "**" / "kb-*.md"), recursive=True)
        elif args.file:
            files = [args.file]
        if not files:
            print(json.dumps({"error": "未指定文件；用 <file> 或 --all"}, ensure_ascii=False)); return
        indexed, total_chunks = _index_files(client, files)
        print(json.dumps({"indexed": indexed, "total_chunks": total_chunks,
                          "collection_count": client.count(collection_name="knowledge_vectors").count},
                         ensure_ascii=False, indent=2))


def cmd_search(args):
    """混合检索（dense+sparse RRF），写 search_log。"""
    with db_client() as client:
        dv, sv = _embed_query(args.query)
        flt = _build_filter(args.status, args.type, args.domain)
        res = client.query_points(
            collection_name=args.collection,
            prefetch=[
                Prefetch(query=dv.tolist(), using="dense", limit=args.topk * 4, filter=flt),
                Prefetch(query=SparseVector(indices=sv.indices.tolist(), values=sv.values.tolist()),
                         using="sparse", limit=args.topk * 4, filter=flt),
            ],
            query=FusionQuery(fusion=Fusion.RRF),
            limit=args.topk,
        ).points
        results = [{"score": round(h.score, 4), "kb_id": h.payload.get("kb_id"),
                    "title": h.payload.get("title"), "section": h.payload.get("section"),
                    "type": h.payload.get("type"), "summary": h.payload.get("summary"),
                    "path": h.payload.get("path")} for h in res]
        # 写检索日志
        conn = sqlite_connect(DB)
        conn.execute("INSERT INTO search_log(query,hit_kb_ids,result_count) VALUES(?,?,?)",
                     (args.query, ",".join(sorted({r["kb_id"] for r in results if r["kb_id"]})), len(results)))
        conn.commit(); conn.close()
        print(json.dumps({"query": args.query, "collection": args.collection, "results": results},
                         ensure_ascii=False, indent=2))


def cmd_dedup(args):
    """入库查重：给定文本/文件，返回 knowledge 中相似知识页（按 kb_id 去重聚合）。"""
    with db_client() as client:
        if args.file:
            meta = parse_md(args.file)
            text = f"{meta['title']}。{meta['summary']}" if meta else ""
            exclude = meta["id"] if meta else None
        else:
            text = args.text or ""
            exclude = args.exclude
        dv, sv = _embed_query(text)
        res = client.query_points(
            collection_name="knowledge_vectors",
            prefetch=[Prefetch(query=dv.tolist(), using="dense", limit=30),
                      Prefetch(query=SparseVector(indices=sv.indices.tolist(), values=sv.values.tolist()),
                               using="sparse", limit=30)],
            query=FusionQuery(fusion=Fusion.RRF), limit=30,
        ).points
        seen, hits = {}, []
        for h in res:
            kid = h.payload.get("kb_id")
            if kid == exclude or kid in seen:
                continue
            seen[kid] = True
            hits.append({"score": round(h.score, 4), "kb_id": kid, "title": h.payload.get("title"),
                         "matched_section": h.payload.get("section")})
            if len(hits) >= args.topk:
                break
        likely = [h for h in hits if h["score"] >= args.threshold]
        print(json.dumps({"is_duplicate_risk": len(likely) > 0, "threshold": args.threshold,
                          "candidates": hits}, ensure_ascii=False, indent=2))


def cmd_archive(args):
    """归档：删 knowledge 正文向量 → 写 archive_metadata（仅元数据/概览向量）。"""
    with db_client() as client:
        kb_id = args.kb_id
        # 从现有 knowledge 向量取元数据（取 chunk0）
        pts = client.scroll(collection_name="knowledge_vectors",
                            scroll_filter=Filter(must=[FieldCondition(key="kb_id", match=MatchValue(value=kb_id))]),
                            limit=100, with_payload=True)[0]
        if not pts:
            print(json.dumps({"error": f"knowledge_vectors 中无 {kb_id}"}, ensure_ascii=False)); return
        p0 = next((p for p in pts if p.payload.get("chunk_idx") == 0), pts[0])
        meta = p0.payload
        # 写 archive_metadata（标题+摘要向量）
        text = f"{meta.get('title')}。{meta.get('summary')}"
        dvecs, svecs = _embed_store([text])
        dv, sv = dvecs[0], svecs[0]
        client.upsert(collection_name="archive_metadata", points=[PointStruct(
            id=_point_id(kb_id, 0),
            vector={"dense": dv.tolist(), "sparse": SparseVector(indices=sv.indices.tolist(), values=sv.values.tolist())},
            payload={"kb_id": kb_id, "title": meta.get("title"), "summary": meta.get("summary"),
                     "type": meta.get("type"), "domain": meta.get("domain"),
                     "archived_date": datetime.date.today().isoformat(),
                     "original_path": args.original_path or meta.get("path", "")},
        )])
        _delete_by_kbid(client, "knowledge_vectors", kb_id)  # 删正文向量
        _log("archive_vector", kb_id, "success", {"moved_to": "archive_metadata"})
        print(json.dumps({"archived": kb_id, "knowledge_remaining": client.count(collection_name="knowledge_vectors").count,
                          "archive_count": client.count(collection_name="archive_metadata").count}, ensure_ascii=False, indent=2))


def cmd_restore(args):
    """恢复：archive_metadata → 重建 knowledge 向量（需 md 文件重新向量化正文）。"""
    with db_client() as client:
        kb_id = args.kb_id
        if not args.file:
            print(json.dumps({"error": "恢复需 --file 指向恢复后的 md（重建正文向量）"}, ensure_ascii=False)); return
        # 复用同一 client 重建 knowledge 向量（避免嵌入式锁冲突）
        indexed, total = _index_files(client, [args.file])
        # 删 archive_metadata 中该条
        _delete_by_kbid(client, "archive_metadata", kb_id)
        _log("restore_vector", kb_id, "success", {"from": "archive_metadata", "chunks": total})
        print(json.dumps({"restored": kb_id, "rebuilt_chunks": total,
                          "knowledge_count": client.count(collection_name="knowledge_vectors").count,
                          "archive_remaining": client.count(collection_name="archive_metadata").count},
                         ensure_ascii=False, indent=2))


def cmd_ingest_source(args):
    """清洗入库：向量化 Raw → sources_vectors（按##分chunk，幂等）。"""
    with db_client() as client:
        meta = parse_md(args.file)
        if not meta or not meta["id"]:
            print(json.dumps({"error": "Raw 无 YAML 或无 id"}, ensure_ascii=False)); return
        chunks = chunk_body(meta)
        texts = [c[2] for c in chunks]
        dvecs, svecs = _embed_store(texts)
        points = []
        for (idx, section, _), dv, sv in zip(chunks, dvecs, svecs):
            points.append(PointStruct(
                id=_point_id(meta["id"], idx),
                vector={"dense": dv.tolist(), "sparse": SparseVector(indices=sv.indices.tolist(), values=sv.values.tolist())},
                payload={"kb_id": meta["id"], "source_type": meta["type"] or "raw", "domain": meta["domain"],
                         "title": meta["title"], "summary": meta["summary"],
                         "chunk_idx": idx, "section": section, "path": meta["path"]},
            ))
        _delete_by_kbid(client, "sources_vectors", meta["id"])
        client.upsert(collection_name="sources_vectors", points=points)
        _log("ingest_source", meta["id"], "success", {"chunks": len(points)}, vector_sync="synced")
        print(json.dumps({"ingested": meta["id"], "chunks": len(points),
                          "sources_count": client.count(collection_name="sources_vectors").count}, ensure_ascii=False, indent=2))


def cmd_audit(args):
    """巡检：文件↔向量一致性 + metadata 异常过滤。"""
    with db_client() as client:
        # 1) 文件侧 kb_id（两遍：第一遍建入向索引，第二遍判定关联质量）
        all_files = []       # [(path, meta)]
        referenced_ids = set()  # 被其他页面引用的 kb_id（入向索引）
        for f in glob.glob(str(KNOWLEDGE_DIR / "**" / "kb-*.md"), recursive=True):
            m = parse_md(f)
            if not (m and m["id"]):
                continue
            all_files.append((f, m))
            # 提取本页关联字段里的 kb_id，加入入向索引
            txt = pathlib.Path(f).read_text(encoding='utf-8')
            for k in ["upstream", "depends_on", "related"]:
                mm = re.search(rf'^{k}:\s*$\n((?:[ \t]+-[ \t]*.+\n?)+)', txt, re.M)
                if mm:
                    items = re.findall(r'^[ \t]+-[ \t]*"?(.+?)"?\s*$', mm.group(1), re.M)
                    for item in items:
                        referenced_ids.add(item.strip())

        file_ids = set()
        all_filenames = set()  # 用于双链悬空校验
        lineage = {"isolated": [], "root_source": [], "related_only": [], "no_source_refs": [],
                   "yaml_filename_format": [], "wikilink_to_raw": []}
        for f, m in all_files:
            file_ids.add(m["id"])
            all_filenames.add(pathlib.Path(f).stem)
            # 关联质量检查（直接读 YAML，向量 payload 不含这些字段）
            up, dep, rel, src = m["n_upstream"], m["n_depends_on"], m["n_related"], m["n_source_refs"]
            if up == 0 and dep == 0 and rel == 0:
                if m["id"] in referenced_ids:
                    lineage["root_source"].append(m["id"])   # 根节点：出向全空但被其他页面引用
                else:
                    lineage["isolated"].append(m["id"])       # 真正的孤岛：出向全空且无入向
            elif up == 0 and dep == 0 and rel > 0:
                lineage["related_only"].append(m["id"])       # 疑似滥用 related（A规则纠偏对象）
            if src == 0:
                lineage["no_source_refs"].append(m["id"])     # 无来源（定稿应非空）
            # YAML关联字段格式检查：填文件名(kb-id_标题)而非kb_id(kb-id)
            txt = pathlib.Path(f).read_text(encoding='utf-8')
            for k in ["upstream", "depends_on", "related"]:
                mm = re.search(rf'^{k}:\s*$\n((?:[ \t]+-[ \t]*.+\n?)+)', txt, re.M)
                if mm:
                    items = re.findall(r'^[ \t]+-[ \t]*"?(.+?)"?\s*$', mm.group(1), re.M)
                    for item in items:
                        if re.match(r'^kb-\d{8}-\d+_.+', item):
                            lineage["yaml_filename_format"].append(f"{m['id']} [{k}]")
            # 正文双链指向 Raw 检查
            for link in re.findall(r'\[\[([^\]|]+)(?:\|[^\]]+)?\]\]', m.get("body","")):
                if link.startswith("raw-"):
                    lineage["wikilink_to_raw"].append(f"{m['id']}: [[{link}]]")
        # 2) 向量侧 kb_id
        vec_ids, offset = set(), None
        while True:
            pts, offset = client.scroll(collection_name="knowledge_vectors", limit=256,
                                        with_payload=["kb_id"], offset=offset)
            for p in pts:
                vec_ids.add(p.payload.get("kb_id"))
            if offset is None:
                break
        missing_vec = sorted(file_ids - vec_ids)   # 有文件无向量（待索引）
        orphan_vec = sorted(vec_ids - file_ids)    # 有向量无文件（待清理/已删）
        # 3) metadata 异常（扫 chunk0）
        today = datetime.date.today().isoformat()
        issues = {"maturity_decay": [], "status_conflict": [], "valid_until_expired": []}
        pts = client.scroll(collection_name="knowledge_vectors", limit=1000, with_payload=True)[0]
        for p in pts:
            pl = p.payload
            if pl.get("chunk_idx") != 0:
                continue
            if pl.get("maturity") == "decay":
                issues["maturity_decay"].append(pl.get("kb_id"))
            if pl.get("conflict_status") not in ("", "none", None):
                issues["status_conflict"].append(pl.get("kb_id"))
            vu = pl.get("valid_until")
            if vu and vu not in ("null", "") and vu < today:
                issues["valid_until_expired"].append(pl.get("kb_id"))
        print(json.dumps({
            "consistency": {"file_count": len(file_ids), "vector_kb_count": len(vec_ids),
                            "missing_vector": missing_vec, "orphan_vector": orphan_vec},
            "metadata_issues": issues,
            "lineage_issues": {
                "related_only_count": len(lineage["related_only"]),
                "related_only": lineage["related_only"],
                "isolated_count": len(lineage["isolated"]),
                "isolated": lineage["isolated"],
                "root_source_count": len(lineage["root_source"]),
                "root_source": lineage["root_source"],
                "no_source_refs": lineage["no_source_refs"],
                "yaml_filename_format_count": len(lineage["yaml_filename_format"]),
                "yaml_filename_format": lineage["yaml_filename_format"],
                "wikilink_to_raw_count": len(lineage["wikilink_to_raw"]),
                "wikilink_to_raw": lineage["wikilink_to_raw"],
            },
        }, ensure_ascii=False, indent=2))


def cmd_status(args):
    with db_client() as client:
        counts = {c: client.count(collection_name=c).count
                  for c in ["knowledge_vectors", "sources_vectors", "archive_metadata", "tags_vectors"]}
        conn = sqlite_connect(DB)
        logs = conn.execute("SELECT COUNT(*) FROM log_entries").fetchone()[0]
        searches = conn.execute("SELECT COUNT(*) FROM search_log").fetchone()[0]
        pending = conn.execute("SELECT COUNT(*) FROM pending_raw WHERE status='pending'").fetchone()[0]
        conn.close()
        print(json.dumps({"collections": counts,
                          "logs": {"log_entries": logs, "search_log": searches, "pending_raw": pending}},
                         ensure_ascii=False, indent=2))


def cmd_linkcheck(args):
    """悬空双链检测：扫描知识页/MOC/INDEX 正文 [[...]]，校验目标 .md 是否真实存在。"""
    # 收集库内所有可作为链接目标的文件名（不含 .md）
    existing = set()
    for base in ["02-knowledge", "01-sources", "03-archive", "04-outputs"]:
        for f in glob.glob(str(KB_ROOT / base / "**" / "*.md"), recursive=True):
            existing.add(pathlib.Path(f).stem)
    # 扫描知识页 + MOC + INDEX 的双链
    scan_files = glob.glob(str(KNOWLEDGE_DIR / "**" / "*.md"), recursive=True)
    link_re = re.compile(r'\[\[([^\]]+?)\]\]')
    dangling, total_links = [], 0
    for f in scan_files:
        txt = pathlib.Path(f).read_text(encoding='utf-8')
        for m in link_re.finditer(txt):
            target = m.group(1).split('|')[0].split('#')[0].strip()  # 去 |别名 和 #锚点
            if not target:
                continue
            total_links += 1
            if target not in existing:
                dangling.append({"file": pathlib.Path(f).name, "link_target": target})
    print(json.dumps({"scanned_files": len(scan_files), "total_links": total_links,
                      "dangling_count": len(dangling), "dangling": dangling,
                      "status": "clean" if not dangling else "has_dangling"},
                     ensure_ascii=False, indent=2))


def _batch_core(client, collection, files, payload_fn, op_name, batch_size, resume_done):
    """批处理核心：一次进程内对一批 md 文件向量化入指定 collection。
    - 攒批 embed（跨文件合并所有 chunk 一次性向量化）
    - 按 kb_id 幂等（先删旧再写）
    - 批量 upsert + 批量写日志
    - 断点续传：resume_done 中的 kb_id 跳过
    返回 (ok_ids, skipped_ids, failed)。"""
    # 1) 解析 + 收集所有 chunk（跨文件合并）
    all_texts, index_map, metas = [], [], {}
    ok_ids, skipped, failed = [], [], []
    for f in files:
        try:
            meta = parse_md(f)
        except Exception as e:
            failed.append({"file": str(f), "error": f"parse: {e}"}); continue
        if not meta or not meta["id"]:
            failed.append({"file": str(f), "error": "无YAML或无id"}); continue
        if meta["id"] in resume_done:
            skipped.append(meta["id"]); continue
        _auto_metadata(meta)  # 自动补 collected/language
        chunks = chunk_body(meta)
        metas[meta["id"]] = {"meta": meta, "chunks": chunks}
        for (idx, section, text) in chunks:
            all_texts.append(text)
            index_map.append((meta["id"], idx, section))
    if not all_texts:
        return ok_ids, skipped, failed
    # 2) 一次性攒批 embed（核心提速点）
    dvecs, svecs = _embed_store_batched(all_texts, batch_size=batch_size)
    # 3) 按 kb_id 归组成 points
    points_by_kb = {}
    for (kb_id, idx, section), dv, sv in zip(index_map, dvecs, svecs):
        meta = metas[kb_id]["meta"]
        points_by_kb.setdefault(kb_id, []).append(PointStruct(
            id=_point_id(kb_id, idx),
            vector={"dense": dv.tolist(),
                    "sparse": SparseVector(indices=sv.indices.tolist(), values=sv.values.tolist())},
            payload=payload_fn(meta, idx, section)))
    # 4) 幂等删旧 + 批量 upsert + 收集日志
    log_rows = []
    all_points = []
    for kb_id, pts in points_by_kb.items():
        try:
            _delete_by_kbid(client, collection, kb_id)
            all_points.extend(pts)
            ok_ids.append(kb_id)
            log_rows.append((op_name, kb_id, "success", {"chunks": len(pts)}, "synced"))
        except Exception as e:
            failed.append({"kb_id": kb_id, "error": str(e)})
    if all_points:
        client.upsert(collection_name=collection, points=all_points)
    _log_many(log_rows)
    return ok_ids, skipped, failed


def _detect_changes(files, manifest):
    """两级增量检测：mtime 快筛 → hash 确认。
    返回 (to_index, to_rebuild, unchanged, deleted)
    - to_index:   新文件（不在 manifest）
    - to_rebuild: 内容变更文件（hash 变了）
    - unchanged:  未变更（跳过）
    - deleted:    manifest 有但文件不存在（孤儿）"""
    to_index, to_rebuild, unchanged, deleted = [], [], [], []
    current_ids = set()
    for f in files:
        meta = parse_md(f)
        if not meta or not meta["id"]:
            continue
        kid = meta["id"]
        current_ids.add(kid)
        entry = manifest.get(kid)
        if entry is None:
            to_index.append(f)
            continue
        # mtime 快筛
        try:
            mt = file_mtime(f)
        except OSError:
            to_rebuild.append(f)
            continue
        if mt != entry.get("mtime"):
            # mtime 变了，算 hash 确认
            if file_content_hash(f) != entry.get("content_hash"):
                to_rebuild.append(f)
            else:
                unchanged.append(f)
        else:
            unchanged.append(f)
    # manifest 有但文件不在了
    deleted = [kid for kid in manifest if kid not in current_ids]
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


def _batch_with_manifest(client, collection, files, payload_fn, op_name, batch_size, resume_done, args):
    """批量向量化 + manifest 增量检测。
    --force: 全量重建（不看 manifest）
    --incremental（默认）: mtime+hash 检测，只处理新增+变更
    --resume: 从待处理列表中再排除 log_entries 已成功的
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
    ok, skipped, failed = _batch_core(client, collection, to_process, payload_fn,
                                      op_name, batch_size, set())  # resume 已在外面处理
    elapsed = round(_time.time() - t0, 1)

    # 更新 manifest：为成功处理的文件更新指纹
    for f in to_process:
        meta = parse_md(f)
        if meta and meta["id"] in ok:
            try:
                manifest[meta["id"]] = {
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
        "processed": len(ok), "failed": failed,
        "orphan_in_manifest": deleted_ids if deleted_ids else [],
        "elapsed_sec": elapsed,
        "collection_count": client.count(collection_name=collection).count,
    }


def cmd_batch_index(args):
    """批量向量化知识页 → knowledge_vectors（增量检测 + 攒批 + 断点续传）。"""
    with db_client() as client:
        files = sorted(glob.glob(str(pathlib.Path(args.dir) / "**" / "kb-*.md"), recursive=True))
        resume_done = _resume_set(args, "index_vector")

        def payload_fn(meta, idx, section):
            return {"kb_id": meta["id"], "type": meta["type"], "domain": meta["domain"],
                    "status": meta["status"], "maturity": meta["maturity"],
                    "title": meta["title"], "summary": meta["summary"],
                    "valid_until": meta["valid_until"], "conflict_status": meta["conflict_status"],
                    "chunk_idx": idx, "section": section, "path": meta["path"]}

        result = _batch_with_manifest(client, "knowledge_vectors", files, payload_fn,
                                      "index_vector", args.batch_size, resume_done, args)
        result["dir"] = args.dir
        print(json.dumps(result, ensure_ascii=False, indent=2))


def cmd_batch_ingest(args):
    """批量向量化 Raw → sources_vectors（增量检测 + 攒批 + 断点续传）。"""
    with db_client() as client:
        all_md = glob.glob(str(pathlib.Path(args.dir) / "**" / "*.md"), recursive=True)
        files = sorted(f for f in all_md if not _is_aux_file(f))
        resume_done = _resume_set(args, "ingest_source")

        def payload_fn(meta, idx, section):
            return {"kb_id": meta["id"], "source_type": meta.get("source_type") or meta["type"] or "raw",
                    "domain": meta["domain"], "title": meta["title"], "summary": meta["summary"],
                    "language": meta.get("language"), "chunk_idx": idx, "section": section, "path": meta["path"]}

        result = _batch_with_manifest(client, "sources_vectors", files, payload_fn,
                                      "ingest_source", args.batch_size, resume_done, args)
        result["dir"] = args.dir
        print(json.dumps(result, ensure_ascii=False, indent=2))


# ---------------- CLI ----------------
def cmd_pending(args):
    """管理 pending_raw 状态流转（pending→processing→done/failed），自动写 log_entries。
    用途：提纯/入库定稿时更新 Raw 的待处理状态，避免 AI 直接写 SQL。
    支持 --batch 模式：批量标记多个 raw_id（单次连接，减少进程启动开销）。"""
    valid = {"pending", "processing", "done", "failed"}
    if args.status not in valid:
        print(json.dumps({"error": f"非法 status: {args.status}，合法值: {valid}"}, ensure_ascii=False))
        return

    # 批量模式
    if getattr(args, "batch", None):
        raw_ids = [r.strip() for r in args.batch.split(",") if r.strip()]
        conn = sqlite_connect(DB)
        results, log_rows = [], []
        for rid in raw_ids:
            row = conn.execute("SELECT status FROM pending_raw WHERE raw_id=?", (rid,)).fetchone()
            if not row:
                results.append({"raw_id": rid, "error": "不存在"})
                continue
            old = row[0]
            conn.execute("UPDATE pending_raw SET status=?, updated=datetime('now') WHERE raw_id=?",
                         (args.status, rid))
            log_rows.append(("pending_status", rid, "success",
                             json.dumps({"old": old, "new": args.status}, ensure_ascii=False), "n/a"))
            results.append({"raw_id": rid, "old": old, "new": args.status})
        if log_rows:
            conn.executemany(
                "INSERT INTO log_entries(operation_type,target_id,status,details,vector_sync_status) VALUES(?,?,?,?,?)",
                log_rows)
        conn.commit(); conn.close()
        print(json.dumps({"batch_count": len(results), "status": args.status, "results": results},
                         ensure_ascii=False, indent=2))
        return

    # 单条模式
    conn = sqlite_connect(DB)
    row = conn.execute("SELECT raw_id, status FROM pending_raw WHERE raw_id=?", (args.raw_id,)).fetchone()
    if not row:
        conn.close()
        print(json.dumps({"error": f"pending_raw 中不存在: {args.raw_id}"}, ensure_ascii=False))
        return
    old_status = row[1]
    conn.execute("UPDATE pending_raw SET status=?, updated=datetime('now') WHERE raw_id=?",
                 (args.status, args.raw_id))
    conn.execute(
        "INSERT INTO log_entries(operation_type,target_id,status,details,vector_sync_status) VALUES(?,?,?,?,?)",
        ("pending_status", args.raw_id, "success",
         json.dumps({"old": old_status, "new": args.status}, ensure_ascii=False), "n/a"))
    conn.commit()
    conn.close()
    print(json.dumps({"raw_id": args.raw_id, "old_status": old_status,
                      "new_status": args.status, "logged": True}, ensure_ascii=False))


def cmd_cleanup_vectors(args):
    """清理孤儿向量：manifest 中标记为 deleted 的 kb_id（文件已删除但向量残留）。"""
    manifest = load_manifest()
    # 找出 manifest 中存在的 kb_id，扫描实际文件判断哪些已删除
    deleted_ids = manifest.get("__deleted__", [])
    if not deleted_ids:
        # 主动检测：扫目录找当前文件，manifest 有但不在的是孤儿
        import glob as _glob
        current_ids = set()
        for f in _glob.glob(str(KNOWLEDGE_DIR / "**" / "kb-*.md"), recursive=True):
            m = parse_md(f)
            if m and m["id"]:
                current_ids.add(m["id"])
        deleted_ids = [kid for kid in manifest if kid not in current_ids and not kid.startswith("__")]

    if not deleted_ids:
        print(json.dumps({"message": "无孤儿向量", "cleaned": 0}, ensure_ascii=False))
        return

    with db_client() as client:
        cleaned = []
        for kid in deleted_ids:
            try:
                _delete_by_kbid(client, args.collection, kid)
                cleaned.append(kid)
                manifest.pop(kid, None)
            except Exception as e:
                print(json.dumps({"error": f"清理 {kid} 失败: {e}"}, ensure_ascii=False))
        save_manifest(manifest)
        _log("cleanup_vector", ",".join(cleaned[:10]), "success", {"count": len(cleaned), "collection": args.collection})
        print(json.dumps({"cleaned": len(cleaned), "ids": cleaned,
                          "collection_count": client.count(collection_name=args.collection).count},
                         ensure_ascii=False, indent=2))


def cmd_check_ids(args):
    """扫描知识页目录，检查 kb_id 冲突/缺口，按前缀分组报告下一个可用 ID。

    零 token：纯 Python 扫描文件系统 + 解析 YAML，AI 只读输出的 JSON。
    """
    scan_dir = pathlib.Path(args.dir) if args.dir else KNOWLEDGE_DIR
    if not scan_dir.exists():
        print(json.dumps({"error": f"目录不存在: {scan_dir}"}, ensure_ascii=False))
        return

    import glob as _glob
    ids = {}        # kb_id -> [文件名]（检测冲突）
    domains = {}    # domain -> [kb_id]
    no_id = []      # 无 id 的文件

    for f in sorted(_glob.glob(str(scan_dir / "**" / "*.md"), recursive=True)):
        if _is_aux_file(f):
            continue
        m = parse_md(f)
        if not m:
            continue
        kid = m.get("id", "")
        dom = m.get("domain", "")
        if not kid:
            no_id.append(pathlib.Path(f).name)
            continue
        ids.setdefault(kid, []).append(pathlib.Path(f).name)
        if dom:
            domains.setdefault(dom, []).append(kid)

    # 检测冲突
    duplicates = {k: v for k, v in ids.items() if len(v) > 1}

    # 按前缀分组，找缺口和下一个可用号
    prefix_map = {}
    for kid in ids:
        m = re.match(r'^([A-Za-z]+)-(\d+)$', kid)
        if m:
            prefix = m.group(1).upper()
            num = int(m.group(2))
            prefix_map.setdefault(prefix, {"used": [], "ids": []})
            prefix_map[prefix]["used"].append(num)
            prefix_map[prefix]["ids"].append(kid)

    summary = {}
    for prefix, info in sorted(prefix_map.items()):
        used = sorted(info["used"])
        if used:
            full_range = set(range(used[0], used[-1] + 1))
            gaps = sorted(full_range - set(used))
        else:
            gaps = []
        next_num = (max(used) + 1) if used else 1
        summary[prefix] = {
            "count": len(used),
            "next_id": f"{prefix}-{next_num:03d}",
            "gaps": [f"{prefix}-{g:03d}" for g in gaps],
        }

    result = {
        "total_ids": len(ids),
        "total_files_scanned": sum(len(v) for v in ids.values()) + len(no_id),
        "duplicates": duplicates,
        "no_id_files": no_id,
        "by_prefix": summary,
        "domains": {d: len(v) for d, v in sorted(domains.items())},
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))


def main():
    ap = argparse.ArgumentParser(prog="kb.py", description="知识库向量索引操作工具")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("search", help="混合检索"); p.add_argument("query")
    p.add_argument("--collection", default="knowledge_vectors")
    p.add_argument("--topk", type=int, default=5)
    p.add_argument("--status", default=None); p.add_argument("--type", default=None); p.add_argument("--domain", default=None)
    p.set_defaults(func=cmd_search)

    p = sub.add_parser("index", help="向量化知识页"); p.add_argument("file", nargs="?")
    p.add_argument("--all", action="store_true"); p.set_defaults(func=cmd_index)

    p = sub.add_parser("dedup", help="入库查重"); p.add_argument("--file"); p.add_argument("--text")
    p.add_argument("--exclude", default=None); p.add_argument("--topk", type=int, default=5)
    p.add_argument("--threshold", type=float, default=0.5); p.set_defaults(func=cmd_dedup)

    p = sub.add_parser("archive", help="归档向量"); p.add_argument("kb_id")
    p.add_argument("--original-path", dest="original_path", default=None); p.set_defaults(func=cmd_archive)

    p = sub.add_parser("restore", help="恢复向量"); p.add_argument("kb_id")
    p.add_argument("--file"); p.set_defaults(func=cmd_restore)

    p = sub.add_parser("ingest-source", help="向量化Raw"); p.add_argument("file"); p.set_defaults(func=cmd_ingest_source)

    p = sub.add_parser("batch-index", help="批量向量化知识页目录（增量检测）")
    p.add_argument("dir"); p.add_argument("--batch-size", dest="batch_size", type=int, default=64)
    p.add_argument("--resume", action="store_true")
    p.add_argument("--force", action="store_true", help="强制全量重建（忽略 manifest）")
    p.set_defaults(func=cmd_batch_index)

    p = sub.add_parser("batch-ingest", help="批量向量化Raw目录（增量检测）")
    p.add_argument("dir"); p.add_argument("--batch-size", dest="batch_size", type=int, default=64)
    p.add_argument("--resume", action="store_true")
    p.add_argument("--force", action="store_true", help="强制全量重建（忽略 manifest）")
    p.set_defaults(func=cmd_batch_ingest)

    p = sub.add_parser("audit", help="巡检一致性"); p.set_defaults(func=cmd_audit)
    p = sub.add_parser("linkcheck", help="悬空双链检测"); p.set_defaults(func=cmd_linkcheck)
    p = sub.add_parser("status", help="库状态"); p.set_defaults(func=cmd_status)

    p = sub.add_parser("pending", help="管理pending_raw状态流转")
    p.add_argument("raw_id"); p.add_argument("--status", required=True,
                   choices=["pending","processing","done","failed"])
    p.add_argument("--batch", default=None, help="批量模式：逗号分隔的 raw_id 列表（如 raw-001,raw-002,raw-003）")
    p.set_defaults(func=cmd_pending)

    p = sub.add_parser("cleanup-vectors", help="清理孤儿向量（文件已删除但向量残留）")
    p.add_argument("--collection", required=True)
    p.set_defaults(func=cmd_cleanup_vectors)

    p = sub.add_parser("check-ids", help="检查 kb_id 冲突/缺口，报告下一个可用 ID")
    p.add_argument("dir", nargs="?", default=None, help="扫描目录（默认 02-knowledge）")
    p.set_defaults(func=cmd_check_ids)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
