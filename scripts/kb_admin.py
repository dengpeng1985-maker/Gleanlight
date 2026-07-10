"""kb_admin.py — 知识库管理/状态子命令（从 kb.py 拆出）。
"""
import sys, io, pathlib, json, re, glob
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from kb_utils import *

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

