"""M4+M5: 入库向量化 + 混合检索端到端跑通

流程：扫描 02-knowledge/*.md → 解析 YAML+正文 → dense+sparse 向量化
     → 写入 knowledge_vectors（payload 带 metadata）→ 写日志
     → 混合检索（RRF 融合）验证
"""
import sys, io, glob, sqlite3, pathlib, json, re
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
# 确保能导入同目录的 kb_common（无论从哪运行）
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from qdrant_client.models import PointStruct, SparseVector, Prefetch, FusionQuery, Fusion, NamedVector
from kb_common import get_client, embed_dense, embed_sparse

# 知识库根 = 本脚本所在 scripts/ 的上一级（可移植）
KB_ROOT = pathlib.Path(__file__).resolve().parent.parent
KB = str(KB_ROOT)
DB = KB_ROOT / "_meta" / "logs.db"
client = get_client()

def parse_md(path):
    txt = pathlib.Path(path).read_text(encoding='utf-8')
    m = re.match(r'^---\n(.*?)\n---\n(.*)$', txt, re.S)
    fm, body = m.group(1), m.group(2)
    def field(k):
        mm = re.search(rf'^{k}:\s*"?(.*?)"?\s*$', fm, re.M)
        return mm.group(1) if mm else ""
    return {
        "id": field("id"), "type": field("type"), "domain": field("domain"),
        "status": field("status"), "maturity": field("maturity"),
        "summary": field("summary"), "body": body.strip(),
        "title": re.search(r'^#\s+(.*)$', body, re.M).group(1) if re.search(r'^#\s+(.*)$', body, re.M) else "",
    }

def embed_text(meta):
    # 向量化文本 = 标题 + 摘要 + 正文（E5 推荐加 passage: 前缀）
    return f"passage: {meta['title']}。{meta['summary']} {meta['body']}"

# ---- 入库 ----
print("=== 步骤1：扫描+向量化+写入 knowledge_vectors ===")
files = glob.glob(KB + r"\02-knowledge\**\kb-*.md", recursive=True)
metas = [parse_md(f) for f in files]
texts = [embed_text(m) for m in metas]

print(f"  待入库知识页: {len(metas)} 个，开始向量化（首次会下载模型）...")
dvecs = embed_dense(texts)
svecs = embed_sparse(texts)

conn = sqlite3.connect(DB); cur = conn.cursor()
points = []
for i, m in enumerate(metas):
    pid = i + 1
    dv = dvecs[i].tolist()
    sv = svecs[i]
    assert len(dv) == 1024, f"dense 维度异常: {len(dv)}"
    points.append(PointStruct(
        id=pid,
        vector={"dense": dv, "sparse": SparseVector(indices=sv.indices.tolist(), values=sv.values.tolist())},
        payload={"kb_id": m["id"], "type": m["type"], "domain": m["domain"],
                 "status": m["status"], "maturity": m["maturity"], "title": m["title"], "summary": m["summary"]},
    ))
    cur.execute("INSERT INTO log_entries(operation_type,target_id,status,details) VALUES(?,?,?,?)",
                ("ingest_vector", m["id"], "success", json.dumps({"type": m["type"]}, ensure_ascii=False)))
client.upsert(collection_name="knowledge_vectors", points=points)
conn.commit()
print(f"  ✓ 已写入 {len(points)} 个向量点 + {len(points)} 条日志")
cnt = client.count(collection_name="knowledge_vectors").count
print(f"  ✓ knowledge_vectors 当前点数: {cnt}")

# ---- 混合检索 ----
def hybrid_search(query, topk=3, status_filter="active"):
    from qdrant_client.models import Filter, FieldCondition, MatchValue
    qd = embed_dense([f"query: {query}"])[0].tolist()
    qs = embed_sparse([query])[0]
    flt = Filter(must=[FieldCondition(key="status", match=MatchValue(value=status_filter))])
    res = client.query_points(
        collection_name="knowledge_vectors",
        prefetch=[
            Prefetch(query=qd, using="dense", limit=10, filter=flt),
            Prefetch(query=SparseVector(indices=qs.indices.tolist(), values=qs.values.tolist()),
                     using="sparse", limit=10, filter=flt),
        ],
        query=FusionQuery(fusion=Fusion.RRF),
        limit=topk,
    )
    return res.points

print("\n=== 步骤2：混合检索验证 ===")
conn2 = sqlite3.connect(DB); c2 = conn2.cursor()
for q in ["什么是检索增强生成", "向量检索和关键词检索怎么结合", "BM25"]:
    hits = hybrid_search(q)
    print(f"\n  查询：{q}")
    for h in hits:
        print(f"    [{h.score:.4f}] {h.payload['type']:8} | {h.payload['title']}")
    c2.execute("INSERT INTO search_log(query,hit_kb_ids,result_count) VALUES(?,?,?)",
               (q, ",".join(h.payload["kb_id"] for h in hits), len(hits)))
conn2.commit()
print("\n  ✓ 检索日志已写入 search_log")
conn.close(); conn2.close()
print("\n=== 端到端跑通完成 ===")
