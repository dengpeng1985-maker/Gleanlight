"""kb.py — 知识库向量索引与质量管理工具入口（v1.4.3 finalize-check 字段/分节/type体系对齐）。

各子命令已拆分到 kb_search / kb_index / kb_quality / kb_admin。
本文件只保留 argparse 主入口，保持命令行接口不变。
"""
import sys, io


def _ensure_utf8_stdio():
    """幂等设置 stdout/stderr 为 utf-8（与 kb_utils 同名同实现，先于 import 执行以保证 import 期安全）。"""
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        if stream is None:
            continue
        try:
            enc = getattr(stream, "encoding", None)
            if enc and enc.lower() == "utf-8":
                continue
        except Exception:
            pass
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
                continue
            except Exception:
                pass
        buf = getattr(stream, "buffer", None)
        if buf is not None:
            wrapper = io.TextIOWrapper(buf, encoding="utf-8", errors="replace",
                                       line_buffering=getattr(stream, "line_buffering", False))
            setattr(sys, stream_name, wrapper)


_ensure_utf8_stdio()

import argparse

# 导入各子模块命令函数（保持命令行接口不变）
from kb_search import cmd_search, cmd_dedup
from kb_index import (
    cmd_index, cmd_batch_index, cmd_archive, cmd_restore,
    cmd_ingest_source, cmd_cleanup_vectors, cmd_batch_ingest,
)
from kb_quality import (
    cmd_audit, cmd_linkcheck,
    cmd_validate, cmd_finalize_check, cmd_fix_format,
    cmd_check_ids, cmd_set_status,
)
from kb_admin import cmd_pending, cmd_status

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

    p = sub.add_parser("batch-index", help="批量向量化知识页目录（增量检测 + 流式批处理 + 进度）")
    p.add_argument("dir"); p.add_argument("--batch-size", dest="batch_size", type=int, default=16,
                                          help="embedding mini-batch 大小（默认16，稳定不 OOM）")
    p.add_argument("--pipeline-batch", dest="pipeline_batch", type=int, default=256,
                   help="流式 pipeline 大小（chunks/批，默认256，控制内存峰值）")
    p.add_argument("--resume", action="store_true", help="断点续传：跳过 log_entries 已成功的")
    p.add_argument("--force", action="store_true", help="强制全量重建（忽略 manifest）")
    p.add_argument("--quiet", action="store_true", help="关闭 stderr 进度输出")
    p.set_defaults(func=cmd_batch_index)

    p = sub.add_parser("batch-ingest", help="批量向量化 Raw 目录（增量检测 + 流式批处理 + 进度）")
    p.add_argument("dir"); p.add_argument("--batch-size", dest="batch_size", type=int, default=16,
                                          help="embedding mini-batch 大小（默认16，稳定不 OOM）")
    p.add_argument("--pipeline-batch", dest="pipeline_batch", type=int, default=256,
                   help="流式 pipeline 大小（chunks/批，默认256，控制内存峰值）")
    p.add_argument("--resume", action="store_true", help="断点续传：跳过 log_entries 已成功的")
    p.add_argument("--force", action="store_true", help="强制全量重建（忽略 manifest）")
    p.add_argument("--quiet", action="store_true", help="关闭 stderr 进度输出")
    p.set_defaults(func=cmd_batch_ingest)

    p = sub.add_parser("audit", help="巡检一致性"); p.set_defaults(func=cmd_audit)
    p = sub.add_parser("linkcheck", help="悬空双链检测"); p.set_defaults(func=cmd_linkcheck)
    p = sub.add_parser("status", help="库状态"); p.set_defaults(func=cmd_status)

    p = sub.add_parser("fix-format", help="Markdown 格式合规修复（默认预览，--apply 才执行）")
    p.add_argument("path", help="目录或单个 .md 文件")
    p.add_argument("--level", default="standard", choices=["minimal", "standard", "aggressive"],
                   help="规范级别（默认 standard = A全档 + B1/B3/B5/B6）")
    p.add_argument("--apply", action="store_true",
                   help="实际写盘 + 重建向量（不加则只预览，绝不改动文件）")
    p.add_argument("--dry-run", dest="dry_run", action="store_true",
                   help="兼容别名：默认已是预览态，加不加都只预览")
    p.add_argument("--no-reindex", dest="no_reindex", action="store_true",
                   help="仅 --apply 时有意义：写盘但不自动重建向量")
    p.add_argument("--target", default="auto", choices=["auto", "sources", "knowledge", "both"],
                   help="重建向量的目标层（默认 auto，按文件所属层判断）")
    p.set_defaults(func=cmd_fix_format)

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

    p = sub.add_parser("validate", help="写盘前校验 frontmatter 语法/字段完整性/id格式/关联/正文")
    p.add_argument("path", help="文件或目录路径")
    p.add_argument("--all", action="store_true", help="校验目录下所有 .md 文件")
    p.add_argument("--pre-write", dest="pre_write", action="store_true",
                   help="写盘前模式：只报违规，通过时输出 ✅ 提示")
    p.set_defaults(func=cmd_validate)

    p = sub.add_parser("finalize-check", help="批量定稿审核（6条件：字段+来源+分节+查重+中文+血缘）")
    p.add_argument("path", help="文件或目录路径")
    p.add_argument("--with-dedup", dest="with_dedup", action="store_true",
                   help="启用查重（每文件 dedup 一次，需向量库在线）")
    p.add_argument("--status", default="draft", help="审核的目标状态（默认 draft）")
    p.set_defaults(func=cmd_finalize_check)

    p = sub.add_parser("set-status", help="批量改 status 字段（纯文件操作，零 token；默认预览，--apply 执行）")
    p.add_argument("path", help="文件或目录路径")
    p.add_argument("--from", dest="from_status", default=None, help="只改这个状态的文件（如 draft）")
    p.add_argument("--to", dest="to", required=True, help="目标状态（draft/active/deprecated/archived）")
    p.add_argument("--apply", action="store_true", help="执行写盘（不加则只预览）")
    p.set_defaults(func=cmd_set_status)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
