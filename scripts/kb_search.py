"""kb_search.py — 知识库检索/查重子命令（从 kb.py 拆出）。
"""
import sys, io, pathlib, json, re, glob
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from kb_utils import *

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

