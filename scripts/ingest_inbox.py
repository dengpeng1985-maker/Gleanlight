#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""ingest_inbox.py — inbox→sources 批量转换工具（v1.4.2 修复递归扫描/辅助文件/幂等移动三bug）。

功能：
  扫描 inbox 下所有文件，按格式路由转换，写入 01-sources 目录。
  - .md/.zh.md：剥离旧 frontmatter + SVG 噪音 → 生成新 frontmatter（raw- id）
  - .ipynb：JSON 解析 → 提取 markdown/code cells（跳过 outputs）→ 生成 .md
  - PDF/Word/图片/音视频：路由到对应 extract 脚本（预留接口，未实现则跳过并报告）

不负责向量化（交给 kb.py batch-ingest，职责分离）。

用法：
  python scripts/ingest_inbox.py <inbox目录> [--sources-dir <目录>] [--db <logs.db>]
                                            [--dry-run]
                                            [--move-processed-to <目录>]
                                            [--move-failed-to <目录>]

inbox 原文件处理（v1.1 起）：
  默认行为：原文件**保留在 inbox 不动**（向后兼容旧用法）。
  --move-processed-to <目录>：转换成功且 sources 已写入的原文件移动到该目录（默认建议
      `00-inbox/.processed/<YYYY-MM>/`）。**只移成功项**，失败/需外部工具的留在 inbox。
  --move-failed-to <目录>：将"failed/needs_external"的原文件移动到该目录（与上者互不影响）。
  注：移动而非删除，符合"不物理删除知识资产"原则；可恢复。
"""

import argparse, json, re, pathlib, os, sqlite3, datetime, sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
try:
    import yaml
    _HAS_YAML = True
except ImportError:
    yaml = None; _HAS_YAML = False

# 复用 kb_common 的 Markdown 规范化（normalize_markdown）。
# ingest_inbox 设计上不依赖向量库；若 kb_common 因缺 qdrant 等依赖导入失败，
# 优雅降级为"跳过规范化但继续转换"，不阻断 inbox→sources 流程。
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
try:
    from kb_common import normalize_markdown
    _HAS_NORMALIZE = True
except Exception:
    normalize_markdown = None
    _HAS_NORMALIZE = False

# ============================================================
# 格式路由表：扩展名 → (转换函数, 是否已实现)
# 文档类/AI识别类预留接口，未实现时报"需安装"
# ============================================================
BUILTIN_EXTS = {".md", ".zh.md", ".ipynb"}
ROUTING = {
    ".pdf":   ("pdf_extract.py", "PDF"),
    ".doc":   ("office_extract.py", "Word"),
    ".docx":  ("office_extract.py", "Word"),
    ".xls":   ("office_extract.py", "Excel"),
    ".xlsx":  ("office_extract.py", "Excel"),
    ".ppt":   ("office_extract.py", "PowerPoint"),
    ".pptx":  ("office_extract.py", "PowerPoint"),
    ".png":   ("ocr_extract.py", "图片OCR"),
    ".jpg":   ("ocr_extract.py", "图片OCR"),
    ".jpeg":  ("ocr_extract.py", "图片OCR"),
    ".bmp":   ("ocr_extract.py", "图片OCR"),
    ".webp":  ("ocr_extract.py", "图片OCR"),
    ".mp3":   ("asr_extract.py", "语音ASR"),
    ".mp4":   ("asr_extract.py", "音视频ASR"),
    ".wav":   ("asr_extract.py", "语音ASR"),
    ".m4a":   ("asr_extract.py", "语音ASR"),
}

# 辅助文件/治理文件：不应被当作素材处理（大小写不敏感匹配文件名）
AUX_FILES = {
    "readme.md", "index.md", "agents.md", "changelog.md", ".gitignore",
    ".ds_store", "thumbs.db", "desktop.ini",
}

# ============================================================
# 工具函数
# ============================================================

def get_ext(path):
    """获取扩展名（支持 .zh.md 双扩展）"""
    name = path.name.lower()
    if name.endswith(".zh.md"):
        return ".zh.md"
    return path.suffix.lower()

def is_aux(path):
    return path.name.lower() in AUX_FILES

def _is_skippable_dir(path: pathlib.Path, inbox_root: pathlib.Path) -> bool:
    """判断文件是否位于应跳过的目录下（脚本自身产物/缓存/隐藏目录）。

    排除：
    - 以 '.' 开头的隐藏目录（.processed/、.failed/、.venv/、.git/ 等）
    - Python 缓存目录 __pycache__
    这样避免递归扫描到之前 --move-processed-to/--move-failed-to 移动过去的文件，
    防止重复处理和重复移动（README.md 被误移的根因之一）。
    """
    try:
        rel_parts = path.relative_to(inbox_root).parts
    except ValueError:
        return False
    # 目录部分（不含文件名）
    dir_parts = rel_parts[:-1] if len(rel_parts) > 1 else ()
    for p in dir_parts:
        pl = p.lower()
        if pl.startswith(".") or pl in ("__pycache__",):
            return True
    return False

def extract_date_from_filename(name):
    """从文件名提取日期：2026-06-22_xxx → 20260622"""
    m = re.match(r'(\d{4})-(\d{2})-(\d{2})', name)
    if m:
        return f"{m.group(1)}{m.group(2)}{m.group(3)}", f"{m.group(1)}-{m.group(2)}"
    today = datetime.date.today()
    return today.strftime("%Y%m%d"), today.strftime("%Y-%m")

def extract_type_from_filename(name):
    """从文件名提取 source_type：2026-06-22_article_xxx → article"""
    name = name.rsplit(".", 1)[0]  # 先去扩展名，避免 source_type 带上 .md 后缀导致目录名异常
    parts = name.split("_", 2)
    if len(parts) >= 2:
        return parts[1]
    return "other"

def extract_title_from_filename(name):
    """从文件名提取标题：2026-06-22_article_Harness入门.md → Harness入门"""
    parts = name.rsplit(".", 1)[0].split("_", 2)
    if len(parts) >= 3:
        return parts[2]
    return name.rsplit(".", 1)[0]

def detect_language(text):
    """按中英文字符占比粗判语言"""
    sample = text[:2000]
    han = sum(1 for c in sample if '\u4e00' <= c <= '\u9fff')
    return "zh" if han >= max(20, len(sample) * 0.1) else "en"

def strip_svg_noise(body):
    """删除 web clipping 特有的 SVG 精灵图噪音"""
    # 删除 <svg ...>...</svg> 大块（贪婪匹配整个 svg 块）
    body = re.sub(r'<svg[^>]*>.*?</svg>', '', body, flags=re.S | re.I)
    # 删除散落的 SVG 标签残片
    body = re.sub(r'</?(?:svg|symbol|defs|linearGradient|polygon|path|line|g)\b[^>]*>', '', body, flags=re.I)
    return body.strip()

def parse_old_frontmatter(txt):
    """解析旧 web clipping frontmatter，返回 (meta_dict, body)。
    v1.3.2：优先 yaml.safe_load，缺 yaml 时回退正则（ingest_inbox 设计上不硬依赖 pyyaml）。"""
    if not txt.startswith("---\n"):
        return {}, txt
    end = txt.find("\n---\n", 4)
    if end < 0:
        if txt.endswith("\n---"):
            return {}, txt[4:-4]
        return {}, txt
    fm_str, body = txt[4:end], txt[end+5:]
    meta = {}
    if _HAS_YAML:
        try:
            data = yaml.safe_load(fm_str) or {}
            if isinstance(data, dict):
                meta["title"] = str(data.get("title","")).strip()
                meta["source_url"] = str(data.get("source") or data.get("source_url","")).strip()
                meta["author"] = str(data.get("author","")).strip()
                meta["collected"] = (str(data.get("created") or data.get("published","")).strip()
                                     or datetime.date.today().isoformat())
                meta["description"] = str(data.get("description","")).strip()
                return meta, body
        except yaml.YAMLError:
            pass  # 回退到正则
    # 正则回退（兼容旧/破损 YAML）
    def field(k):
        mm = re.search(rf'^{k}:\s*"?(.*?)"?\s*$', fm_str, re.M)
        return mm.group(1).strip() if mm else ""
    meta["title"] = field("title")
    meta["source_url"] = field("source")
    meta["author"] = field("author")
    meta["collected"] = field("created") or field("published")
    meta["description"] = field("description")
    return meta, body

def ensure_h1_title(body, title):
    """确保 body 以 # 标题 开头（parse_md 靠它提取 title）"""
    if re.match(r'^#\s+', body, re.M):
        return body
    return f"# {title}\n\n{body}"

def make_new_frontmatter(raw_id, source_type, title, collected, language, originality,
                         source_url="", author=""):
    """生成符合 raw-rules §2.1 的新 frontmatter"""
    lines = [
        f'---',
        f'id: "{raw_id}"',
        f'source_type: "{source_type}"',
        f'collected: "{collected}"',
        f'originality: "{originality}"',
        f'language: "{language}"',
        f'title: "{title}"',
    ]
    if source_url:
        lines.append(f'source_url: "{source_url}"')
    if author:
        lines.append(f'author: "{author}"')
    lines.append('---')
    return '\n'.join(lines)

# ============================================================
# 转换器：.md / .zh.md
# ============================================================

def _apply_normalize(content, file_dir):
    """对生成的 Raw 内容跑 normalize_markdown(level=standard)。
    返回 (规范化后内容, violations)。依赖缺失时降级：原样返回 + 标记。"""
    if not _HAS_NORMALIZE:
        return content, [{"rule": "skipped", "msg": "normalize_markdown 不可用（kb_common 导入失败），已跳过规范化"}]
    try:
        return normalize_markdown(content, level="standard", file_dir=file_dir)
    except Exception as e:
        return content, [{"rule": "error", "msg": f"规范化异常，已跳过: {e}"}]


def convert_md(path, raw_id, source_type, date_ymd, date_ym):
    """转换 .md/.zh.md web clipping → 标准 Raw 格式"""
    txt = path.read_text(encoding='utf-8', errors='replace')
    old_meta, body = parse_old_frontmatter(txt)

    # 清理 SVG 噪音
    body = strip_svg_noise(body)

    # 提取标题
    title = old_meta.get("title") or extract_title_from_filename(path.name)

    # 确保以 # 标题 开头
    body = ensure_h1_title(body, title)

    # 判定语言和 originality
    is_zh_variant = path.name.lower().endswith(".zh.md")
    language = "zh" if is_zh_variant else detect_language(body)
    originality = "derivative" if is_zh_variant else "reposted"

    # 生成 frontmatter
    fm = make_new_frontmatter(
        raw_id=raw_id, source_type=source_type, title=title,
        collected=old_meta.get("collected") or f"{date_ymd[:4]}-{date_ymd[4:6]}-{date_ymd[6:8]}",
        language=language, originality=originality,
        source_url=old_meta.get("source_url", ""), author=old_meta.get("author", "")
    )

    content = f"{fm}\n\n{body}\n"
    content, nv = _apply_normalize(content, path.parent)
    new_name = path.name.rsplit(".zh.md", 1)[0] + ".md" if is_zh_variant else path.name
    return new_name, content, {
        "source_type": source_type, "language": language, "originality": originality,
        "title": title, "source_url": old_meta.get("source_url", ""),
        "normalize_violations": nv,
    }

# ============================================================
# 转换器：.ipynb
# ============================================================

def convert_ipynb(path, raw_id, source_type, date_ymd, date_ym):
    """转换 .ipynb → .md（提取 cells，跳过 outputs）"""
    nb = json.loads(path.read_text(encoding='utf-8', errors='replace'))
    cells = nb.get("cells", [])

    title = extract_title_from_filename(path.name)
    body_parts = []

    for cell in cells:
        ctype = cell.get("cell_type", "")
        source = cell.get("source", "")
        if isinstance(source, list):
            source = "".join(source)
        # ipynb 的 source 已是正确字符串，无需额外处理换行
        source = source.replace("\\n", "\n") if "\\n" in source and "\n" not in source else source

        if ctype == "markdown":
            body_parts.append(source.strip())
        elif ctype == "code":
            # 代码块用 ```python 包裹，跳过 outputs
            body_parts.append(f"```python\n{source.strip()}\n```")
        # 跳过 raw cell 和 outputs

    body = "\n\n".join(body_parts)
    body = ensure_h1_title(body, title)

    language = detect_language(body)
    # 课程代码：如果是 DLAI 系列且中文占比低，可能是中英混合
    if "DLAI" in path.name:
        language = "zh" if detect_language(body) == "zh" else "en"

    fm = make_new_frontmatter(
        raw_id=raw_id, source_type=source_type, title=title,
        collected=f"{date_ymd[:4]}-{date_ymd[4:6]}-{date_ymd[6:8]}",
        language=language, originality="original"
    )

    new_name = path.stem + ".md"
    content = f"{fm}\n\n{body}\n"
    content, nv = _apply_normalize(content, path.parent)
    return new_name, content, {
        "source_type": source_type, "language": language, "originality": "original",
        "title": title, "source_url": "",
        "normalize_violations": nv,
    }

# ============================================================
# 路由分发
# ============================================================

def route_and_convert(path, raw_id, date_ymd, date_ym):
    """按扩展名路由到对应转换器，返回 (new_name, content, meta) 或 None"""
    ext = get_ext(path)
    source_type = extract_type_from_filename(path.name)

    # 内置转换
    if ext == ".md":
        return convert_md(path, raw_id, source_type, date_ymd, date_ym)
    elif ext == ".zh.md":
        return convert_md(path, raw_id, source_type, date_ymd, date_ym)
    elif ext == ".ipynb":
        # .ipynb 的 source_type 细分：DLAI → course
        if "DLAI" in path.name:
            source_type = "course"
        return convert_ipynb(path, raw_id, source_type, date_ymd, date_ym)

    # 外部工具路由（预留接口）
    if ext in ROUTING:
        script_name, tool_name = ROUTING[ext]
        return None, None, {"error": f"需外部工具 {tool_name}（{script_name}），本脚本暂未集成，请手动处理"}

    return None, None, {"error": f"不支持的格式: {ext}"}

# ============================================================
# 主流程
# ============================================================

def main():
    ap = argparse.ArgumentParser(prog="ingest_inbox.py",
                                 description="inbox→sources 批量转换工具")
    ap.add_argument("inbox_dir", help="inbox 目录路径")
    ap.add_argument("--sources-dir", default="01-sources", help="sources 输出目录（默认 01-sources）")
    ap.add_argument("--db", default=None, help="logs.db 路径（不指定则不写 pending_raw）")
    ap.add_argument("--dry-run", action="store_true", help="只预览，不实际写文件")
    ap.add_argument("--move-processed-to", default=None,
                    help="将转换成功的原文件移动到该目录（按 YYYY-MM 分子目录）；不指定则原文件留在 inbox")
    ap.add_argument("--move-failed-to", default=None,
                    help="将转换失败/需外部工具的原文件移动到该目录（按 YYYY-MM 分子目录）")
    args = ap.parse_args()

    inbox = pathlib.Path(args.inbox_dir)
    sources = pathlib.Path(args.sources_dir)
    if not inbox.exists():
        print(json.dumps({"error": f"inbox 不存在: {inbox}"}, ensure_ascii=False))
        return

    # 1) 扫描所有文件（递归，跳过辅助文件 + 跳过脚本自身产物/隐藏/缓存目录）
    all_files = sorted(
        f for f in inbox.rglob("*")
        if f.is_file() and not is_aux(f) and not _is_skippable_dir(f, inbox)
    )
    if not all_files:
        print(json.dumps({"message": "inbox 无文件可处理"}, ensure_ascii=False))
        return

    # 2) 按日期分组生成 raw id
    date_counters = {}
    results = {"total": len(all_files), "converted": 0, "skipped": 0,
               "needs_external": [], "failed": [], "details": []}
    pending_rows = []
    # 原文件移动收集：[(src_path, date_ym, raw_id_or_None)]
    moves_success = []  # 转换成功 + sources 写入成功的
    moves_failed = []   # 失败/需外部工具的

    for f in all_files:
        ext = get_ext(f)
        date_ymd, date_ym = extract_date_from_filename(f.name)

        # 生成 raw id
        seq = date_counters.get(date_ymd, 0) + 1
        date_counters[date_ymd] = seq
        raw_id = f"raw-{date_ymd}-{seq:03d}"

        try:
            new_name, content, meta = route_and_convert(f, raw_id, date_ymd, date_ym)

            if meta.get("error"):
                # 需外部工具或不支持的格式
                if ext in ROUTING:
                    results["needs_external"].append({"file": f.name, "tool": ROUTING[ext][1]})
                else:
                    results["failed"].append({"file": f.name, "error": meta["error"]})
                results["skipped"] += 1
                moves_failed.append((f, date_ym, None))
                continue

            # 目标路径：01-sources/<source_type>/<YYYY-MM>/<new_name>
            source_type = meta.get("source_type", "other")
            dst_dir = sources / source_type / date_ym
            dst = dst_dir / new_name

            # 幂等：已存在则跳过（视为已成功——dst 已存在说明历史上已成功转换过）
            if dst.exists():
                results["skipped"] += 1
                results["details"].append({"file": f.name, "status": "exists", "dst": str(dst)})
                # 不加入 moves_success：dst 已存在说明该文件历史上已成功处理过，
                # 源文件若仍在 inbox 中是用户重复投放或上次误扫，不应再次移动
                continue

            if not args.dry_run:
                dst_dir.mkdir(parents=True, exist_ok=True)
                dst.write_text(content, encoding='utf-8')

            results["converted"] += 1
            nv = meta.get("normalize_violations") or []
            if nv:
                results.setdefault("normalize_violations", []).append({"file": f.name, "violations": nv})
            results["details"].append({
                "file": f.name, "status": "converted" if not args.dry_run else "dry_run",
                "raw_id": raw_id, "dst": str(dst), "meta": {
                    "source_type": meta.get("source_type"),
                    "language": meta.get("language"),
                    "originality": meta.get("originality"),
                    "title": meta.get("title"),
                }
            })
            moves_success.append((f, date_ym, raw_id))

            # 收集 pending_raw 记录
            pending_rows.append({
                "raw_id": raw_id,
                "raw_path": str(dst),
                "source_type": meta.get("source_type", "other"),
                "metadata_json": json.dumps({
                    "title": meta.get("title"),
                    "language": meta.get("language"),
                    "originality": meta.get("originality"),
                    "source_url": meta.get("source_url", ""),
                    "original_file": f.name,
                }, ensure_ascii=False)
            })

        except Exception as e:
            results["failed"].append({"file": f.name, "error": str(e)})
            results["skipped"] += 1
            moves_failed.append((f, date_ym, None))

    # 3) 写 pending_raw 表
    if pending_rows and args.db and not args.dry_run:
        db_path = pathlib.Path(args.db)
        if db_path.exists():
            conn = sqlite3.connect(db_path)
            for row in pending_rows:
                conn.execute(
                    "INSERT OR REPLACE INTO pending_raw (raw_id, raw_path, source_type, metadata_json, status) "
                    "VALUES (?, ?, ?, ?, 'pending')",
                    (row["raw_id"], row["raw_path"], row["source_type"], row["metadata_json"])
                )
            conn.commit()
            conn.close()
            results["pending_raw_written"] = len(pending_rows)

    # 4) 移动原文件（v1.1 起，可选；不指定参数则原文件留在 inbox）
    if not args.dry_run and (args.move_processed_to or args.move_failed_to):
        def _do_move(buckets, target_root, kind):
            moved = []
            errors = []
            target_root = pathlib.Path(target_root)
            for src, ym, rid in buckets:
                if not src.exists():
                    continue
                sub = target_root / (ym or "unknown")
                try:
                    sub.mkdir(parents=True, exist_ok=True)
                    dst = sub / src.name
                    # 防覆盖：同名加序号
                    n = 1
                    while dst.exists():
                        dst = sub / f"{src.stem}__dup{n}{src.suffix}"
                        n += 1
                    src.replace(dst)
                    moved.append({"src": str(src), "dst": str(dst), "raw_id": rid})
                except OSError as e:
                    errors.append({"src": str(src), "error": str(e)})
            return moved, errors

        if args.move_processed_to:
            mv, err = _do_move(moves_success, args.move_processed_to, "processed")
            if mv:
                results["moved_processed"] = mv
            if err:
                results["moved_processed_errors"] = err

        if args.move_failed_to:
            mv, err = _do_move(moves_failed, args.move_failed_to, "failed")
            if mv:
                results["moved_failed"] = mv
            if err:
                results["moved_failed_errors"] = err

    # 5) 清理空目录（移动后 inbox 可能残留空目录壳；跳过隐藏目录如 .processed/.git）
    if not args.dry_run:
        cleaned_dirs = []
        for root, dirs, files in os.walk(inbox, topdown=False):
            for d in dirs:
                if d.startswith(".") or d in ("__pycache__",):
                    continue  # 不清理隐藏/缓存目录，避免误删
                dir_path = pathlib.Path(root) / d
                try:
                    if not any(dir_path.iterdir()):
                        dir_path.rmdir()
                        cleaned_dirs.append(str(dir_path))
                except OSError:
                    pass
        if cleaned_dirs:
            results["cleaned_empty_dirs"] = cleaned_dirs

    # 6) 输出报告
    results["pending_raw_collected"] = len(pending_rows)
    results["normalize_violations_total"] = sum(
        len(x["violations"]) for x in results.get("normalize_violations", []))
    results["normalize_available"] = _HAS_NORMALIZE
    print(json.dumps(results, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
