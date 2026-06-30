"""M2-a: 初始化 _meta/logs.db（4 表 + 索引）"""
import sqlite3, pathlib

# 知识库根 = 本脚本所在 scripts/ 的上一级（可移植，复制目录后自动适配）
KB_ROOT = pathlib.Path(__file__).resolve().parent.parent
DB = KB_ROOT / "_meta" / "logs.db"
conn = sqlite3.connect(DB)
c = conn.cursor()

# 1. log_entries 操作日志
c.execute("""
CREATE TABLE IF NOT EXISTS log_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    operation_type TEXT NOT NULL,
    target_id TEXT,
    status TEXT NOT NULL,
    details TEXT,
    vector_sync_status TEXT DEFAULT 'synced',
    timestamp TEXT NOT NULL DEFAULT (datetime('now'))
)""")

# 2. log_entries_archive 90天归档
c.execute("""
CREATE TABLE IF NOT EXISTS log_entries_archive (
    id INTEGER PRIMARY KEY,
    operation_type TEXT NOT NULL,
    target_id TEXT,
    status TEXT NOT NULL,
    details TEXT,
    vector_sync_status TEXT,
    timestamp TEXT NOT NULL
)""")

# 3. search_log 检索日志
c.execute("""
CREATE TABLE IF NOT EXISTS search_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    query TEXT NOT NULL,
    hit_kb_ids TEXT,
    result_count INTEGER,
    timestamp TEXT NOT NULL DEFAULT (datetime('now'))
)""")

# 4. pending_raw 待提纯状态机
c.execute("""
CREATE TABLE IF NOT EXISTS pending_raw (
    raw_id TEXT PRIMARY KEY,
    raw_path TEXT NOT NULL,
    source_type TEXT NOT NULL,
    metadata_json TEXT,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK(status IN ('pending','processing','done','failed','skipped')),
    assigned_task_id TEXT,
    created TEXT NOT NULL DEFAULT (datetime('now')),
    updated TEXT NOT NULL DEFAULT (datetime('now'))
)""")

# 索引
c.execute("CREATE INDEX IF NOT EXISTS idx_log_target ON log_entries(target_id)")
c.execute("CREATE INDEX IF NOT EXISTS idx_log_ts ON log_entries(timestamp)")
c.execute("CREATE INDEX IF NOT EXISTS idx_search_ts ON search_log(timestamp)")
c.execute("CREATE INDEX IF NOT EXISTS idx_pending_status ON pending_raw(status)")

conn.commit()
tables = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
print("logs.db 初始化完成，表:", tables)
conn.close()
