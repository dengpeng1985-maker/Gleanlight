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

def get_models():
    global _dense, _sparse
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

def embed_dense(texts):
    d, _ = get_models()
    return list(d.embed(texts))

def embed_sparse(texts):
    _, s = get_models()
    return list(s.embed(texts))
