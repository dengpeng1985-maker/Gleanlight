"""kb_quality.py — 知识库质量/校验/巡检子命令（从 kb.py 拆出）。
"""
import sys, io, pathlib, json, re, glob, datetime
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from kb_utils import *

def cmd_audit(args):
    """巡检：文件↔向量一致性 + metadata 异常 + 格式合规 + manifest 漂移。
    单次文件扫描（避免重复 IO），metadata 分页+chunk0 过滤（避免大库漏检）。"""
    from kb_common import detect_format_violations
    with db_client() as client:
        # 1) 文件侧：单遍扫描，同时建入向索引、检测关联/格式/YAML 等（消除重复 IO）
        all_files = []       # [(path, meta, raw_text)]
        referenced_ids = set()  # 被其他页面引用的 kb_id（入向索引）
        file_ids = set()
        all_filenames = set()
        lineage = {"isolated": [], "root_source": [], "related_only": [], "no_source_refs": [],
                   "yaml_filename_format": [], "wikilink_to_raw": []}
        fmt_violations = []      # markdown_format_violation：文件 id
        fmt_details = {}         # kb_id -> [violation 列表]
        hash_drift = []
        manifest = load_manifest()

        for f in glob.glob(str(KNOWLEDGE_DIR / "**" / "kb-*.md"), recursive=True):
            try:
                m = parse_md(f)
                if not (m and m.get("id")):
                    continue
                raw_text = pathlib.Path(f).read_text(encoding='utf-8')
            except Exception:
                continue
            all_files.append((f, m, raw_text))
            kid = m["id"]
            file_ids.add(kid)
            all_filenames.add(pathlib.Path(f).stem)

            # 入向引用提取 + YAML 格式检查（v1.3.2：改用 yaml.safe_load，兼容锚点/引用）
            fm_str_aud, _body_aud = _split_frontmatter(raw_text)
            _fm_data = _yaml_safe_load(fm_str_aud) if fm_str_aud else None
            if _fm_data:
                for k in ["upstream", "depends_on", "related"]:
                    for item in _as_list(_fm_data.get(k)):
                        item = str(item).strip()
                        if not item:
                            continue
                        referenced_ids.add(item)
                        # YAML 关联字段填了文件名(kb-id_标题)而非 kb-id(kb-id) -> 格式违规
                        if re.match(r'^kb-\d{8}-\d+_.+', item):
                            lineage["yaml_filename_format"].append(f"{kid} [{k}]")
            else:
                # 回退正则（YAML 解析失败时）
                for k in ["upstream", "depends_on", "related"]:
                    mm = re.search(rf'^{k}:\s*$\n((?:[ \t]+-[ \t]*.+\n?)+)', raw_text, re.M)
                    if mm:
                        items = re.findall(r'^[ \t]+-[ \t]*"?(.+?)"?\s*$', mm.group(1), re.M)
                        for item in items:
                            item = item.strip()
                            referenced_ids.add(item)
                            if re.match(r'^kb-\d{8}-\d+_.+', item):
                                lineage["yaml_filename_format"].append(f"{kid} [{k}]")

            # 关联质量
            up, dep, rel, src = m["n_upstream"], m["n_depends_on"], m["n_related"], m["n_source_refs"]
            if up == 0 and dep == 0 and rel == 0:
                if kid in referenced_ids:
                    lineage["root_source"].append(kid)
                else:
                    lineage["isolated"].append(kid)
            elif up == 0 and dep == 0 and rel > 0:
                lineage["related_only"].append(kid)
            if src == 0:
                lineage["no_source_refs"].append(kid)

            # 格式合规检测（用轻量 detect_format_violations，比 normalize 快）
            try:
                viols = detect_format_violations(raw_text, file_dir=pathlib.Path(f).parent)
                if viols:
                    fmt_violations.append(kid)
                    fmt_details[kid] = viols
            except Exception:
                pass

            # manifest hash 漂移
            try:
                rec = manifest.get(kid)
                if rec and rec.get("content_hash"):
                    if file_content_hash(f) != rec["content_hash"]:
                        hash_drift.append(kid)
            except Exception:
                pass

            # 正文双链指向 Raw 检查
            for link in re.findall(r'\[\[([^\]|]+)(?:\|[^\]]+)?\]\]', m.get("body", "")):
                if link.startswith("raw-"):
                    lineage["wikilink_to_raw"].append(f"{kid}: [[{link}]]")

        # 2) 向量侧 kb_id（分页 scroll）
        vec_ids, offset = set(), None
        while True:
            pts, offset = client.scroll(collection_name="knowledge_vectors", limit=512,
                                        with_payload=["kb_id"], offset=offset)
            for p in pts:
                kid = p.payload.get("kb_id")
                if kid:
                    vec_ids.add(kid)
            if offset is None:
                break
        missing_vec = sorted(file_ids - vec_ids)
        orphan_vec = sorted(vec_ids - file_ids)

        # 3) metadata 异常：分页 + chunk_idx=0 过滤（避免大库漏检）
        today = datetime.date.today().isoformat()
        issues = {"maturity_decay": [], "status_conflict": [], "valid_until_expired": []}
        offset = None
        while True:
            pts, offset = client.scroll(
                collection_name="knowledge_vectors",
                limit=512,
                with_payload=True,
                scroll_filter=Filter(must=[FieldCondition(key="chunk_idx", match=MatchValue(value=0))]),
                offset=offset,
            )
            for p in pts:
                pl = p.payload or {}
                if pl.get("maturity") == "decay":
                    issues["maturity_decay"].append(pl.get("kb_id"))
                if pl.get("conflict_status") not in ("", "none", None):
                    issues["status_conflict"].append(pl.get("kb_id"))
                vu = pl.get("valid_until")
                if vu and vu not in ("null", "") and vu < today:
                    issues["valid_until_expired"].append(pl.get("kb_id"))
            if offset is None:
                break
        # 4) 失败日志统计（按操作类型分组）
        conn = sqlite_connect(DB)
        try:
            rows = conn.execute(
                "SELECT operation_type, target_id, details FROM log_entries WHERE status='failed' ORDER BY timestamp DESC"
            ).fetchall()
            log_failures = {}
            for op, tid, detail in rows:
                log_failures.setdefault(op, []).append({"target_id": tid, "details": detail})
        finally:
            conn.close()

        # 5) 重复向量风险：按 title 聚合，找相同/空 title 的 kb_id
        title_to_kids = {}
        for f, m, _ in all_files:
            title = m.get("title") or ""
            kid = m.get("id")
            title_to_kids.setdefault(title, []).append(kid)
        duplicate_titles = {t: kids for t, kids in title_to_kids.items() if len(kids) > 1}

        # 6) 文件大小异常：过小（<500B）或过大（>50KB）
        size_anomaly = {"too_small": [], "too_large": []}
        for f, m, _ in all_files:
            try:
                sz = pathlib.Path(f).stat().st_size
                kid = m.get("id")
                if sz < 500:
                    size_anomaly["too_small"].append({"kb_id": kid, "file": pathlib.Path(f).name, "bytes": sz})
                elif sz > 50 * 1024:
                    size_anomaly["too_large"].append({"kb_id": kid, "file": pathlib.Path(f).name, "bytes": sz})
            except OSError:
                pass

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
            "format_issues": {
                "markdown_format_violation_count": len(fmt_violations),
                "markdown_format_violation": sorted(fmt_violations),
                "markdown_format_details": fmt_details,
                "manifest_hash_drift_count": len(hash_drift),
                "manifest_hash_drift": sorted(hash_drift),
            },
            "log_failures": {
                "total": sum(len(v) for v in log_failures.values()),
                "by_operation": log_failures,
            },
            "duplicate_risk": {
                "duplicate_title_count": len(duplicate_titles),
                "duplicate_titles": duplicate_titles,
            },
            "size_anomaly": size_anomaly,
        }, ensure_ascii=False, indent=2))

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

def cmd_fix_format(args):
    """格式合规修复：对目录/文件跑 normalize_markdown，规范表格/标题/代码块空行等。

    **默认预览（不写盘）**，必须显式加 --apply 才实际修改并重建向量（类似 terraform plan/apply）。
    - 默认 level=standard（A 全档 + B1/B3/B5/B6）。
    - --apply：实际写盘 + 默认自动重建对应向量（不加则只预览，绝不改动文件）。
    - --dry-run：兼容别名，默认已是预览态，加不加都只预览。
    - --no-reindex：仅在 --apply 时有意义——写盘但不自动重建向量。
    - --target：sources/knowledge/both/auto（默认 auto，按文件所属层判断）。
    幂等：对已规范文件再次运行无变化。
    """
    import difflib
    # 预览态：未加 --apply 即预览（--dry-run 为兼容别名，始终预览）
    preview = (not getattr(args, "apply", False)) or getattr(args, "dry_run", False)
    root = pathlib.Path(args.path)
    if not root.exists():
        print(json.dumps({"error": f"路径不存在: {args.path}"}, ensure_ascii=False)); return

    # 收集待处理 .md（排除辅助文件）
    if root.is_file():
        files = [str(root)]
    else:
        files = sorted(f for f in glob.glob(str(root / "**" / "*.md"), recursive=True)
                       if not _is_aux_file(f))

    modified, unchanged, failures, violations = [], [], [], []
    touched_layers = set()  # {"sources","knowledge"}
    for f in files:
        try:
            p = pathlib.Path(f)
            original = p.read_text(encoding='utf-8')
            new_text, viol = normalize_markdown(original, level=args.level, file_dir=p.parent)
            if viol:
                violations.append({"file": p.name, "violations": viol})
            if new_text == original:
                unchanged.append(p.name)
                continue
            # 统计行级 diff 规模
            diff = list(difflib.unified_diff(original.splitlines(), new_text.splitlines(),
                                             lineterm="", n=1))
            added = sum(1 for d in diff if d.startswith("+") and not d.startswith("+++"))
            # 提取前 3 个 hunk 供预览（每个 hunk 从 @@ 开始；跳过 ---/+++ 文件头）
            hunks, cur = [], None
            for d in diff:
                if d.startswith("@@"):
                    if cur:
                        hunks.append(cur)
                    if len(hunks) >= 3:  # 已收满 3 个，停止
                        cur = None
                        break
                    cur = [d]
                elif cur is not None:
                    cur.append(d)
            if cur:
                hunks.append(cur)
            preview_diff = ["\n".join(h) for h in hunks[:3]]
            rec = {"file": str(p), "diff_added_lines": added, "diff_preview": preview_diff}
            if not preview:
                p.write_text(new_text, encoding='utf-8')
            modified.append(rec)
            # 判断所属层（用于重建向量）
            sp = str(p).replace("\\", "/")
            if "/02-knowledge/" in sp:
                touched_layers.add("knowledge")
            elif "/01-sources/" in sp:
                touched_layers.add("sources")
        except Exception as e:
            failures.append({"file": f, "error": str(e)})

    result = {
        "path": args.path, "level": args.level, "mode": "preview" if preview else "apply",
        "scanned": len(files), "modified": modified, "modified_count": len(modified),
        "unchanged_count": len(unchanged), "violations": violations,
        "failures": failures,
    }

    # 写日志（仅 --apply 实际修改时）
    if not preview and modified:
        _log("fix_format", str(root), "success",
             {"modified_count": len(modified), "level": args.level})

    # 自动重建向量（方式2：--apply 时默认开启，--no-reindex 关闭）
    reindex = {"triggered": False, "reason": None, "results": {}}
    do_reindex = (not preview) and (not args.no_reindex) and modified
    # --target 覆盖自动判断
    if args.target and args.target != "auto":
        if args.target == "both":
            target_layers = {"sources", "knowledge"}
        else:
            target_layers = {args.target}
    else:
        target_layers = touched_layers

    if do_reindex and target_layers:
        reindex["triggered"] = True
        # 只重建被 fix-format 实际修改的文件（不暴力全量重建），按所属层分组
        mod_by_layer = {"knowledge": [], "sources": []}
        for rec in modified:
            sp = str(rec["file"]).replace("\\", "/")
            if "/02-knowledge/" in sp:
                mod_by_layer["knowledge"].append(rec["file"])
            elif "/01-sources/" in sp:
                mod_by_layer["sources"].append(rec["file"])
        # 用户显式指定 --target 时允许扩大/缩小范围；auto 自动按 touched 处理
        layers_to_run = sorted(target_layers)
        with db_client() as client:
            for layer in layers_to_run:
                fs = sorted(mod_by_layer.get(layer, []))
                if not fs:
                    reindex["results"][layer] = {"skipped": "目标层无修改文件"}
                    continue
                if layer == "knowledge":
                    def pf_k(meta, idx, section):
                        return {"kb_id": meta["id"], "type": meta["type"], "domain": meta["domain"],
                                "status": meta["status"], "maturity": meta["maturity"],
                                "title": meta["title"], "summary": meta["summary"],
                                "valid_until": meta["valid_until"], "conflict_status": meta["conflict_status"],
                                "chunk_idx": idx, "section": section, "path": meta["path"]}
                    ok, sk, fail, tc = _batch_core(
                        client, "knowledge_vectors", fs, pf_k, "fix_format_reindex",
                        embedding_batch_size=16, resume_done=set(),
                        pipeline_batch=256, progress=True)
                    reindex["results"]["knowledge"] = {
                        "processed": len(ok), "failed": len(fail), "skipped": len(sk), "total_chunks": tc}
                elif layer == "sources":
                    def pf_s(meta, idx, section):
                        return {"kb_id": meta["id"], "source_type": meta.get("source_type") or meta["type"] or "raw",
                                "domain": meta["domain"], "title": meta["title"], "summary": meta["summary"],
                                "language": meta.get("language"), "chunk_idx": idx, "section": section, "path": meta["path"]}
                    ok, sk, fail, tc = _batch_core(
                        client, "sources_vectors", fs, pf_s, "fix_format_reindex",
                        embedding_batch_size=16, resume_done=set(),
                        pipeline_batch=256, progress=True)
                    reindex["results"]["sources"] = {
                        "processed": len(ok), "failed": len(fail), "skipped": len(sk), "total_chunks": tc}
        # 更新 manifest 中被改文件的指纹
        manifest = load_manifest()
        for rec in modified:
            f = rec["file"]
            try:
                m = parse_md(f)
                if m and m.get("id"):
                    manifest[m["id"]] = {
                        "path": str(f),
                        "mtime": file_mtime(f),
                        "content_hash": file_content_hash(f),
                        "indexed_at": datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
                    }
            except Exception:
                pass
        save_manifest(manifest)
    elif preview and modified:
        reindex["reason"] = "预览态未重建向量；确认无误后加 --apply 实际修改并重建"
    elif not preview and modified and args.no_reindex:
        reindex["reason"] = "--no-reindex 指定，已跳过向量重建；请稍后手动跑 kb.py batch-index/batch-ingest --force"
    elif not modified:
        reindex["reason"] = "无文件被修改，无需重建"

    result["reindex"] = reindex
    # 预览态给出下一步提示
    if preview:
        if modified:
            result["hint"] = f"以上为预览（未改动任何文件）。确认无误后重跑并加 --apply 实际执行：kb.py fix-format {args.path} --apply"
        else:
            result["hint"] = "预览完成：无文件需要修改。"
    print(json.dumps(result, ensure_ascii=False, indent=2))

def cmd_check_ids(args):
    """扫描知识页目录，检查 kb_id 冲突/缺口，按前缀分组报告下一个可用 ID。

    v1.3.3 优化：
    - 加 stderr 进度输出（每 50 文件打一行）
    - 轻量解析（只取 id+domain，不完整 parse_md 全部字段）
    - ID 格式正则兼容多段（kb-YYYYMMDD-HHMMSS）
    - 检测 frontmatter 缺 id 的情况（标注原因）

    零 token：纯 Python 扫描文件系统 + 解析 YAML，AI 只读输出的 JSON。
    """
    import time as _t
    scan_dir = pathlib.Path(args.dir) if args.dir else KNOWLEDGE_DIR
    if not scan_dir.exists():
        print(json.dumps({"error": f"目录不存在: {scan_dir}"}, ensure_ascii=False))
        return

    import glob as _glob
    ids = {}        # kb_id -> [文件名]（检测冲突）
    domains = {}    # domain -> [kb_id]
    no_id = []      # 无 id 的文件（含原因）
    parse_failures = []  # parse_md 返回 None 的文件

    all_files = sorted(f for f in _glob.glob(str(scan_dir / "**" / "*.md"), recursive=True)
                       if not _is_aux_file(f))
    n = len(all_files)
    t0 = _t.time()
    for i, f in enumerate(all_files, 1):
        # 轻量解析：只取 id + domain
        md = _parse_id_domain_only(f)
        if md is None:
            parse_failures.append(pathlib.Path(f).name)
            continue
        kid = md.get("id", "")
        dom = md.get("domain", "")
        if not kid:
            no_id.append({"file": pathlib.Path(f).name, "reason": "frontmatter 缺 id 字段或 id 为空"})
            continue
        ids.setdefault(kid, []).append(pathlib.Path(f).name)
        if dom:
            domains.setdefault(dom, []).append(kid)
        if i % 50 == 0 or i == n:
            _progress(f"[check-ids] {i}/{n} ids={len(ids)} no_id={len(no_id)} "
                      f"elapsed={_format_eta(_t.time()-t0)}")

    # 检测冲突
    duplicates = {k: v for k, v in ids.items() if len(v) > 1}

    # 按前缀分组，找缺口和下一个可用号
    # v1.3.3：ID 格式正则兼容多段（kb-YYYYMMDD-HHMMSS = kb-20260709-220001）
    # 策略：取第一个段为 prefix，最后一段为序号
    prefix_map = {}
    for kid in ids:
        m = re.match(r'^([A-Za-z]+)(-\d+)+$', kid)
        if m:
            prefix = m.group(1).upper()
            # 取所有数字段，最后一个作为序号
            num_strs = re.findall(r'-(\d+)', kid)
            # 用所有数字段拼接成"复合序号"用于排序（如 20260709220001）
            # 但分组时用第一段数字做主分组维度
            if num_strs:
                # 用最后一段数字作为序号（适合 kb-NNN 和 kb-日期-序号）
                last_num = int(num_strs[-1])
                prefix_map.setdefault(prefix, {"used": [], "ids": []})
                prefix_map[prefix]["used"].append(last_num)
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
        "total_files_scanned": n,
        "duplicates": duplicates,
        "no_id_files": no_id,
        "parse_failures": parse_failures,
        "by_prefix": summary,
        "domains": {d: len(v) for d, v in sorted(domains.items())},
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))

def cmd_validate(args):
    """写盘前校验（P0）：检查知识页文件的 frontmatter 语法/字段完整性/id格式/关联质量/正文结构。
    在写盘前或写盘后立即跑，拦截"缺 id/锚点/字段名错误/YAML 语法错"等问题。

    用法：
      kb.py validate <file>              # 单文件
      kb.py validate <dir> --all         # 批量校验目录
      kb.py validate <file> --pre-write  # 写盘前模式（只报违规，通过的文件不输出明细）
    """
    import time as _t
    target = pathlib.Path(args.path)
    if not target.exists():
        print(json.dumps({"error": f"路径不存在: {args.path}"}, ensure_ascii=False)); return

    if target.is_file():
        files = [str(target)]
    elif args.all:
        files = sorted(f for f in glob.glob(str(target / "**" / "*.md"), recursive=True)
                       if not _is_aux_file(f))
    else:
        print(json.dumps({"error": "目录需加 --all 才能批量校验"}, ensure_ascii=False)); return

    pre_write = getattr(args, "pre_write", False)
    # 必填字段（写盘前校验：核心字段必须有；其余在 finalize-check 定稿时校验）
    # v1.4.3 修正：与存量页字段对齐，移除 Raw 字段 language/collected
    required_fields = ["id", "title", "type", "status", "domain", "summary",
                       "created", "updated", "maturity", "source_refs"]
    # 关联字段（list）
    link_fields = ["upstream", "depends_on", "related", "source_refs", "aliases", "tags"]

    valid_files, invalid_files = [], []
    t0 = _t.time()
    n = len(files)
    for i, f in enumerate(files, 1):
        issues = []
        try:
            raw = pathlib.Path(f).read_text(encoding='utf-8')
        except OSError as e:
            invalid_files.append({"file": f, "issues": [f"读取失败: {e}"]})
            continue

        # 1. frontmatter 存在性
        fm_str, body = _split_frontmatter(raw)
        if fm_str is None:
            issues.append("无 YAML frontmatter（缺少 --- 分隔符）")
            invalid_files.append({"file": f, "issues": issues})
            continue

        # 2. YAML 语法合法性
        data = _yaml_safe_load(fm_str, path_for_err=f)
        if data is None:
            issues.append("YAML 语法错误（yaml.safe_load 解析失败，如锚点/缩进错误）")
            invalid_files.append({"file": f, "issues": issues})
            continue

        # 3. 必填字段完整性（valid_until/conflict_status 允许 null/none/空）
        nullable_fields = {"valid_until", "conflict_status"}
        for k in required_fields:
            v = data.get(k)
            if k in nullable_fields:
                continue  # 这两个字段允许 null/none/空
            if v is None or (isinstance(v, str) and not v.strip()):
                issues.append(f"必填字段缺失或为空: {k}")

        # 4. id 格式合规（兼容 kb-YYYYMMDD-HHMMSS 和 kb-NNN 两种格式）
        kid = _as_str(data.get("id"))
        if kid:
            # 匹配 kb-数字 或 kb-日期-时间 或 kb-日期-序号 等多段格式
            if not re.match(r'^[A-Za-z]+(-\d+)+$', kid):
                issues.append(f"id 格式不合规: '{kid}'（应为 字母-数字[-数字...] 格式）")

        # 5. 关联字段值是纯 kb_id（不含下划线标题后缀）
        for k in link_fields:
            items = _as_list(data.get(k))
            for item in items:
                item_str = str(item).strip()
                if not item_str:
                    continue
                # 关联值含下划线+标题 -> 是文件名而非 kb_id（兼容多段 ID 如 kb-20260628-090001_标题）
                if re.match(r'^[A-Za-z]+(-\d+)+_.+', item_str):
                    issues.append(f"{k} 字段填了文件名而非 kb_id: '{item_str}'（应去掉 _标题后缀）")

        # 6. source_refs 非空（定稿条件 2）
        src_refs = _as_list(data.get("source_refs"))
        if not src_refs:
            issues.append("source_refs 为空（定稿条件 2：需有来源）")

        # 7. 正文以 # 标题开头
        if body and not re.match(r'^#\s+', body.strip()):
            issues.append("正文未以 # 一级标题开头")

        # 8. 关联质量（定稿条件 6）：related 非空时 upstream+depends_on 至少一个非空
        n_up = len(_as_list(data.get("upstream")))
        n_dep = len(_as_list(data.get("depends_on")))
        n_rel = len(_as_list(data.get("related")))
        if n_rel > 0 and n_up == 0 and n_dep == 0:
            issues.append("related 非空但 upstream+depends_on 全空（定稿条件 6：需有强关联，见 lineage-rules.md §2.1）")

        if issues:
            invalid_files.append({"file": f, "issues": issues})
        else:
            valid_files.append(f)

        # 进度
        if i % 20 == 0 or i == n:
            elapsed = _t.time() - t0
            _progress(f"[validate] {i}/{n} valid={len(valid_files)} invalid={len(invalid_files)} "
                      f"elapsed={_format_eta(elapsed)}")

    result = {
        "path": args.path, "total": n, "valid_count": len(valid_files),
        "invalid_count": len(invalid_files),
        "invalid_files": invalid_files,
        "passed": len(invalid_files) == 0,
    }
    if pre_write and len(invalid_files) == 0:
        result["hint"] = "✅ 校验通过，可以写盘"
    elif pre_write and len(invalid_files) > 0:
        result["hint"] = f"⛔ {len(invalid_files)} 个文件校验不通过，请修复后再写盘"
    print(json.dumps(result, ensure_ascii=False, indent=2))

def cmd_finalize_check(args):
    """批量定稿审核：检查目录下所有 draft 知识页是否满足 6 个定稿条件。

    6 个定稿条件（wiki-page-lifecycle.md §2）：
    1. 必填字段完整（11 血缘字段 + summary）
    2. 有来源（source_refs 非空）
    3. required + mandatory 分节齐全（按 type）
    4. 通过查重（可选 --with-dedup，需向量库在线）
    5. 正文主体为中文
    6. 血缘有效（upstream + depends_on 不应同时为空，纯一手案例例外）

    用法：
      kb.py finalize-check <dir>             # 审核目录下所有 draft
      kb.py finalize-check <dir> --with-dedup  # 含查重（每文件 dedup 一次）
      kb.py finalize-check <file>            # 单文件审核
      kb.py finalize-check <dir> --status active  # 审核已 active 的（复查）
    """
    import time as _t
    target = pathlib.Path(args.path)
    if not target.exists():
        print(json.dumps({"error": f"路径不存在: {args.path}"}, ensure_ascii=False)); return

    if target.is_file():
        files = [str(target)]
    else:
        files = sorted(f for f in glob.glob(str(target / "**" / "*.md"), recursive=True)
                       if not _is_aux_file(f))

    filter_status = getattr(args, "status", None) or "draft"
    with_dedup = getattr(args, "with_dedup", False)

    def _check_loop(dedup_client=None):
        """主审核循环（无 dedup 时 dedup_client=None；有 dedup 时由外部 with 管理）"""
        results = []
        ready_count = 0
        t0 = _t.time()
        n = len(files)
        for i, f in enumerate(files, 1):
            item = {"file": f, "ready": True, "issues": [], "conditions": {}}
            try:
                raw = pathlib.Path(f).read_text(encoding='utf-8')
            except OSError as e:
                item["ready"] = False
                item["issues"].append(f"读取失败: {e}")
                results.append(item); continue

            fm_str, body = _split_frontmatter(raw)
            if fm_str is None:
                item["ready"] = False
                item["issues"].append("无 YAML frontmatter")
                results.append(item); continue

            data = _yaml_safe_load(fm_str, path_for_err=f)
            if data is None:
                item["ready"] = False
                item["issues"].append("YAML 语法错误")
                results.append(item); continue

            # 状态过滤：只审 draft（或指定状态）
            file_status = _as_str(data.get("status"))
            if filter_status and file_status != filter_status:
                continue  # 跳过非目标状态

            kid = _as_str(data.get("id"))
            ktype = _as_str(data.get("type"))

            # ---- 条件 1：必填字段完整 ----
            c1_issues = []
            for k in FINALIZE_REQUIRED_FIELDS:
                if k in FINALIZE_NULLABLE_FIELDS:
                    continue
                v = data.get(k)
                if v is None or (isinstance(v, str) and not v.strip()):
                    c1_issues.append(k)
            item["conditions"]["1_fields"] = {"pass": len(c1_issues) == 0, "missing": c1_issues}
            if c1_issues:
                item["issues"].append(f"条件1-缺字段: {', '.join(c1_issues)}")
                item["ready"] = False

            # ---- 条件 2：有来源 ----
            src_refs = _as_list(data.get("source_refs"))
            c2 = len(src_refs) > 0
            item["conditions"]["2_source"] = {"pass": c2, "source_refs_count": len(src_refs)}
            if not c2:
                item["issues"].append("条件2-source_refs 为空")
                item["ready"] = False

            # ---- 条件 3：required + mandatory 分节齐全 ----
            c3_issues = []
            c3_warnings = []
            sections_found = set()
            for sm in re.finditer(r'^##\s+(.+)$', body, re.M):
                sections_found.add(sm.group(1).strip())
            if ktype in FINALIZE_SECTION_REQ:
                req = FINALIZE_SECTION_REQ[ktype]
                # 已废弃 type 给警告但不阻断
                if ktype in FINALIZE_DEPRECATED_TYPES:
                    hint = req.get("_deprecated", "旧版 type，建议迁移")
                    c3_warnings.append(f"type '{ktype}' 为旧版（{hint}），后续请迁移")
                # required：必须存在（子串包含匹配：标题含关键词即可）
                for r_sec in req["required"]:
                    if not any(r_sec in s for s in sections_found):
                        c3_issues.append(f"必填分节缺失: {r_sec}")
                # mandatory：列表中的分节名是"或"关系（同一分节的不同写法，任一子串匹配即可）
                mandatory_matched = False
                for m_sec in req["mandatory"]:
                    if any(m_sec in s for s in sections_found):
                        mandatory_matched = True
                        break
                if req["mandatory"] and not mandatory_matched:
                    c3_issues.append(f"强制分节缺失: {'/'.join(req['mandatory'])}")
            else:
                # 未知 type：给警告但不阻断（存量页可能用了自定义 type，工具不应卡死）
                c3_warnings.append(f"未知 type '{ktype}'，跳过分节检查（如为新 type 请在 writing-rules.md 和 FINALIZE_SECTION_REQ 中登记）")
            item["conditions"]["3_sections"] = {
                "pass": len(c3_issues) == 0, "issues": c3_issues, "warnings": c3_warnings,
                "sections_found": sorted(sections_found)
            }
            if c3_issues:
                item["issues"].extend(c3_issues)
                item["ready"] = False
            if c3_warnings:
                item.setdefault("warnings", []).extend(c3_warnings)

            # ---- 条件 4：查重（可选）----
            if with_dedup and dedup_client and kid:
                try:
                    dv, sv = _embed_query(f"{_as_str(data.get('title'))}。{_as_str(data.get('summary'))}")
                    res = dedup_client.query_points(
                        collection_name="knowledge_vectors",
                        prefetch=[Prefetch(query=dv.tolist(), using="dense", limit=10),
                                  Prefetch(query=SparseVector(indices=sv.indices.tolist(), values=sv.values.tolist()),
                                           using="sparse", limit=10)],
                        query=FusionQuery(fusion=Fusion.RRF), limit=10,
                    ).points
                    dup_hits = []
                    for h in res:
                        h_kid = h.payload.get("kb_id")
                        if h_kid == kid:
                            continue
                        if h.score >= 0.5:
                            dup_hits.append({"kb_id": h_kid, "score": round(h.score, 4),
                                             "title": h.payload.get("title")})
                    c4 = len(dup_hits) == 0
                    item["conditions"]["4_dedup"] = {"pass": c4, "duplicate_risk": dup_hits}
                    if not c4:
                        item["issues"].append(f"条件4-查重风险: {len(dup_hits)} 个相似（≥0.5）")
                        item["ready"] = False
                except Exception as e:
                    item["conditions"]["4_dedup"] = {"pass": True, "error": f"查重失败: {e}"}
            else:
                item["conditions"]["4_dedup"] = {"pass": True, "skipped": "未启用 --with-dedup"}

            # ---- 条件 5：正文主体为中文 ----
            body_text = re.sub(r'^---.*?---\s*', '', raw, flags=re.S)  # 去掉 frontmatter
            body_text = re.sub(r'```.*?```', '', body_text, flags=re.S)  # 去掉代码块
            body_text = re.sub(r'\[.*?\]\(.*?\)', '', body_text)  # 去掉链接
            han = sum(1 for c in body_text if '\u4e00' <= c <= '\u9fff')
            total_alpha = sum(1 for c in body_text if c.isalpha())
            ratio = han / total_alpha if total_alpha > 0 else 0
            c5 = ratio >= 0.3  # 30% 中文字符占比（允许代码/英文专有词）
            item["conditions"]["5_chinese"] = {"pass": c5, "chinese_ratio": round(ratio, 2)}
            if not c5:
                item["issues"].append(f"条件5-中文占比 {ratio:.0%}（需≥30%）")
                item["ready"] = False

            # ---- 条件 6：血缘有效 ----
            n_up = len(_as_list(data.get("upstream")))
            n_dep = len(_as_list(data.get("depends_on")))
            n_rel = len(_as_list(data.get("related")))
            item.setdefault("warnings", [])
            if n_rel > 0 and n_up == 0 and n_dep == 0:
                # 有弱关联但无强关联：按 lineage-rules §2.1 必须修
                c6 = False
                c6_msg = "related 非空但 upstream+depends_on 全空（需有强关联，见 lineage-rules §2.1）"
                item["issues"].append(f"条件6-{c6_msg}")
                item["ready"] = False
            elif n_up == 0 and n_dep == 0 and n_rel == 0:
                # 血缘全空：纯一手案例/原始概念/领域根节点可例外，改为警告不阻断
                c6 = True
                c6_msg = "血缘全空（若是纯一手案例/原始概念/领域根节点可例外，建议确认）"
                item["warnings"].append(c6_msg)
            else:
                c6 = True
                c6_msg = ""
            item["conditions"]["6_lineage"] = {"pass": c6, "msg": c6_msg,
                                               "n_upstream": n_up, "n_depends_on": n_dep, "n_related": n_rel}

            if item["ready"]:
                ready_count += 1
            results.append(item)

            # 进度
            if i % 20 == 0 or i == n:
                elapsed = _t.time() - t0
                _progress(f"[finalize-check] {i}/{n} ready={ready_count} not_ready={len(results)-ready_count} "
                          f"elapsed={_format_eta(elapsed)}")

        return results, ready_count

    if with_dedup:
        with db_client() as dedup_client:
            results, ready_count = _check_loop(dedup_client)
    else:
        results, ready_count = _check_loop(None)

    summary = {
        "path": args.path, "total_scanned": len(files), "total_reviewed": len(results),
        "ready": ready_count, "not_ready": len(results) - ready_count,
        "pass_rate": f"{ready_count}/{len(results)}" if results else "0/0",
        "results": results,
    }
    if ready_count == len(results) and results:
        summary["hint"] = f"✅ {ready_count} 篇全部满足定稿条件，可批量定稿（draft->active）"
    elif results:
        summary["hint"] = f"⛔ {len(results)-ready_count} 篇不满足定稿条件，需修复后再定稿"
    print(json.dumps(summary, ensure_ascii=False, indent=2))

def cmd_set_status(args):
    """批量修改知识页的 status 字段（纯文件操作，不动正文，零 token）。

    设计：审核与执行分离。
    - finalize-check 负责审核（只读）
    - 用户确认报告后，用本命令批量改 status（工具完成，不耗 Agent token）

    安全：
    - 默认预览（列出不改），--apply 才写盘
    - 用正则替换 `^status: xxx` 单行，不 yaml.dump（避免锚点/格式变化）
    - 只改 status 字段，不动正文/其他字段

    用法：
      kb.py set-status <dir> --from draft --to active          # 预览
      kb.py set-status <dir> --from draft --to active --apply   # 执行
      kb.py set-status <file> --to deprecated --apply           # 单文件
    """
    import time as _t
    target = pathlib.Path(args.path)
    if not target.exists():
        print(json.dumps({"error": f"路径不存在: {args.path}"}, ensure_ascii=False)); return

    if target.is_file():
        files = [str(target)]
    else:
        files = sorted(f for f in glob.glob(str(target / "**" / "*.md"), recursive=True)
                       if not _is_aux_file(f))

    from_status = getattr(args, "from_status", None)
    to_status = args.to
    valid_statuses = {"draft", "active", "deprecated", "archived"}
    if to_status not in valid_statuses:
        print(json.dumps({"error": f"非法 status: {to_status}，合法值: {valid_statuses}"}, ensure_ascii=False))
        return

    apply = getattr(args, "apply", False)
    changed, skipped_no_match, skipped_no_fm, skipped_parse = [], [], [], []
    t0 = _t.time()
    n = len(files)
    for i, f in enumerate(files, 1):
        try:
            raw = pathlib.Path(f).read_text(encoding='utf-8')
        except OSError:
            skipped_no_fm.append(f); continue

        fm_str, body = _split_frontmatter(raw)
        if fm_str is None:
            skipped_no_fm.append(f); continue

        # 取当前 status
        data = _yaml_safe_load(fm_str, path_for_err=f)
        if data is None:
            skipped_parse.append(f); continue
        cur_status = _as_str(data.get("status"))

        # from_status 过滤
        if from_status and cur_status != from_status:
            skipped_no_match.append({"file": pathlib.Path(f).name, "current_status": cur_status})
            continue

        if cur_status == to_status:
            skipped_no_match.append({"file": pathlib.Path(f).name, "current_status": cur_status,
                                     "reason": f"已经是 {to_status}"})
            continue

        if apply:
            # 正则替换 `^status: xxx` 行（保持缩进/引号风格）
            new_raw, count = re.subn(
                rf'(^status:\s*)["\']?{re.escape(cur_status)}["\']?\s*$',
                rf'\g<1>{to_status}',
                raw, count=1, flags=re.M
            )
            if count == 0:
                # fallback：status 行格式异常，用通用替换
                new_raw, count = re.subn(
                    r'(^status:\s*).*$', rf'\g<1>{to_status}', raw, count=1, flags=re.M)
            if count > 0:
                pathlib.Path(f).write_text(new_raw, encoding='utf-8')

        changed.append({"file": pathlib.Path(f).name, "id": _as_str(data.get("id")),
                        "from": cur_status, "to": to_status})

        if i % 50 == 0 or i == n:
            _progress(f"[set-status] {i}/{n} changed={len(changed)} "
                      f"skipped={len(skipped_no_match)} elapsed={_format_eta(_t.time()-t0)}")

    result = {
        "path": args.path, "from": from_status or "(any)", "to": to_status,
        "mode": "applied" if apply else "preview (加 --apply 执行)",
        "total_scanned": n, "changed_count": len(changed),
        "skipped_no_match": len(skipped_no_match),
        "skipped_no_frontmatter": len(skipped_no_fm),
        "skipped_parse_failure": len(skipped_parse),
        "changed": changed,
    }
    if apply and len(changed) > 0:
        result["hint"] = (f"✅ {len(changed)} 篇 status 已改为 {to_status}。"
                          f"建议接下来：kb.py batch-index <dir> 重建向量")
    elif not apply and len(changed) > 0:
        result["hint"] = f"预览：{len(changed)} 篇将从 {from_status or '(any)'} 改为 {to_status}（加 --apply 执行）"
    elif len(changed) == 0:
        result["hint"] = "无匹配文件（检查 --from 参数或目录路径）"
    print(json.dumps(result, ensure_ascii=False, indent=2))

