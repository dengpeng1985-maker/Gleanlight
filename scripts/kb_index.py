"""kb_index.py — 知识库向量索引子命令（从 kb.py 拆出）。
"""
import sys, io, pathlib, json, re, glob, datetime
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from kb_utils import *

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
        indexed, total_chunks, failures = _index_files(client, files)
        print(json.dumps({"indexed": indexed, "total_chunks": total_chunks, "failures": failures,
                          "collection_count": client.count(collection_name="knowledge_vectors").count},
                         ensure_ascii=False, indent=2))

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
        indexed, total, failures = _index_files(client, [args.file])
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

def cmd_batch_index(args):
    """批量向量化知识页 → knowledge_vectors（增量检测 + 流式批处理 + 断点续传 + 进度）。"""
    global _PROGRESS_ENABLED
    _PROGRESS_ENABLED = not getattr(args, "quiet", False)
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
                                      "index_vector", args.batch_size, resume_done, args,
                                      pipeline_batch=args.pipeline_batch,
                                      progress=not getattr(args, "quiet", False))
        result["dir"] = args.dir
        print(json.dumps(result, ensure_ascii=False, indent=2))

def cmd_batch_ingest(args):
    """批量向量化 Raw → sources_vectors（增量检测 + 流式批处理 + 断点续传 + 进度）。"""
    global _PROGRESS_ENABLED
    _PROGRESS_ENABLED = not getattr(args, "quiet", False)
    with db_client() as client:
        all_md = glob.glob(str(pathlib.Path(args.dir) / "**" / "*.md"), recursive=True)
        files = sorted(f for f in all_md if not _is_aux_file(f))
        resume_done = _resume_set(args, "ingest_source")

        def payload_fn(meta, idx, section):
            return {"kb_id": meta["id"], "source_type": meta.get("source_type") or meta["type"] or "raw",
                    "domain": meta["domain"], "title": meta["title"], "summary": meta["summary"],
                    "language": meta.get("language"), "chunk_idx": idx, "section": section, "path": meta["path"]}

        result = _batch_with_manifest(client, "sources_vectors", files, payload_fn,
                                      "ingest_source", args.batch_size, resume_done, args,
                                      pipeline_batch=args.pipeline_batch,
                                      progress=not getattr(args, "quiet", False))
        result["dir"] = args.dir
        print(json.dumps(result, ensure_ascii=False, indent=2))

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

