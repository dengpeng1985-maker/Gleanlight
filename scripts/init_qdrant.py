"""M2-b: 初始化 .qdrant 嵌入式（4 collection，dense+sparse）"""
from qdrant_client.models import Distance, VectorParams, SparseVectorParams, Modifier
from kb_common import get_client, COLLECTIONS, DENSE_DIM

client = get_client()

# knowledge/sources/archive: dense + sparse 混合；tags: 仅 dense
hybrid = ["knowledge_vectors", "sources_vectors", "archive_metadata"]

for name in COLLECTIONS:
    if client.collection_exists(name):
        print(f"  已存在，跳过: {name}")
        continue
    if name in hybrid:
        client.create_collection(
            collection_name=name,
            vectors_config={"dense": VectorParams(size=DENSE_DIM, distance=Distance.COSINE)},
            sparse_vectors_config={"sparse": SparseVectorParams(modifier=Modifier.IDF)},
        )
    else:  # tags_vectors 仅 dense
        client.create_collection(
            collection_name=name,
            vectors_config={"dense": VectorParams(size=DENSE_DIM, distance=Distance.COSINE)},
        )
    print(f"  已创建: {name}")

print("Qdrant collections:", [c.name for c in client.get_collections().collections])
