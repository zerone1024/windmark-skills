#!/usr/bin/env python3
"""
Zero-dependency CLI for managing a local Markdown KnowledgeVault (LLM Wiki).
Supports: init, stats, search (CJK + English friendly), lint, brief.
Uses $KB_VAULT_PATH (defaults to ~/KnowledgeVault).
"""

import argparse
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


WIKI_SUBDIRS = ("studies", "cards", "concepts", "cases", "quotes")
TYPE_TO_DIR = {
    "raw": ("raw",),
    "studies": ("wiki/studies",),
    "cards": ("wiki/cards",),
    "concepts": ("wiki/concepts",),
    "cases": ("wiki/cases",),
    "quotes": ("wiki/quotes",),
    "voice": ("voice",),
    "wiki": ("wiki/studies", "wiki/cards", "wiki/concepts", "wiki/cases", "wiki/quotes"),
    "all": ("wiki/cards", "wiki/cases", "wiki/quotes", "wiki/concepts", "wiki/studies", "voice", "raw"),
}


def resolve_vault(vault_arg: Optional[str]) -> Path:
    return Path(vault_arg or os.environ.get("KB_VAULT_PATH") or (Path.home() / "KnowledgeVault")).expanduser().resolve()


def parse_frontmatter(text: str) -> Tuple[Dict[str, Any], str]:
    """Minimal YAML frontmatter parser (stdlib only)."""
    if not text.startswith("---\n") and not text.startswith("---\r\n"):
        return {}, text
    m = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n?", text, flags=re.DOTALL)
    if not m:
        return {}, text
    raw_yaml = m.group(1)
    body = text[m.end() :]
    meta: Dict[str, Any] = {}
    current_list_key: Optional[str] = None

    for line in raw_yaml.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("- ") and current_list_key:
            val = stripped[2:].strip().strip('"').strip("'")
            meta.setdefault(current_list_key, []).append(val)
            continue
        current_list_key = None
        if ":" not in line:
            continue
        key, val = line.split(":", 1)
        key = key.strip()
        val = val.strip()
        if not val:
            meta[key] = []
            current_list_key = key
        elif val.startswith("[") and val.endswith("]"):
            inner = val[1:-1].strip()
            items = [x.strip().strip('"').strip("'") for x in inner.split(",") if x.strip()] if inner else []
            meta[key] = items
        else:
            meta[key] = val.strip('"').strip("'")
    return meta, body


def normalize_source_refs(meta: Dict[str, Any]) -> List[str]:
    ref = meta.get("source_ref")
    if not ref:
        return []
    if isinstance(ref, list):
        return [str(x).strip() for x in ref if str(x).strip()]
    return [str(ref).strip()]


def extract_wikilinks(text: str) -> List[str]:
    links = []
    for m in re.finditer(r"\[\[([^\]]+)\]\]", text):
        raw_target = m.group(1).split("|", 1)[0].split("#", 1)[0].strip()
        if raw_target:
            links.append(raw_target)
    return links


def tokenize_query(query: str) -> List[str]:
    """Split query into meaningful English words and Chinese bigrams/chunks."""
    q = query.strip().lower()
    if not q:
        return []
    tokens: List[str] = []
    # Full whitespace-delimited chunks
    for part in re.split(r"[\s,，。、；;：:？?！!()（）\[\]【】/]+", q):
        part = part.strip()
        if not part:
            continue
        tokens.append(part)
        # Add Chinese bigrams for better partial matching on long Chinese phrases
        cjk_runs = re.findall(r"[\u4e00-\u9fff]+", part)
        for run in cjk_runs:
            if len(run) >= 3:
                for i in range(len(run) - 1):
                    tokens.append(run[i : i + 2])
    # Deduplicate preserving order
    seen = set()
    unique: List[str] = []
    for t in tokens:
        if t not in seen:
            seen.add(t)
            unique.append(t)
    return unique


def iter_markdown_files(vault: Path, rel_dirs: Tuple[str, ...]) -> List[Path]:
    files: List[Path] = []
    for rel in rel_dirs:
        base = vault / rel
        if not base.exists():
            continue
        for p in sorted(base.rglob("*.md")):
            if p.name.startswith("_") or p.name.lower() == "readme.md":
                continue
            files.append(p)
    return files


def score_document(path: Path, vault: Path, query: str, tokens: List[str]) -> Optional[Dict[str, Any]]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return None
    meta, body = parse_frontmatter(text)
    rel_path = str(path.relative_to(vault))
    title = str(meta.get("title") or path.stem)
    tags = meta.get("tags") or []
    tags_str = " ".join(tags) if isinstance(tags, list) else str(tags)

    title_low = title.lower()
    tags_low = tags_str.lower()
    path_low = rel_path.lower()
    body_low = body.lower()
    q_low = query.strip().lower()

    score = 0.0
    matched_tokens: List[str] = []

    if q_low and q_low in title_low:
        score += 18.0
    if q_low and q_low in body_low:
        score += 10.0

    for tok in tokens:
        hit = False
        if tok in title_low:
            score += 8.0
            hit = True
        if tok in tags_low:
            score += 6.0
            hit = True
        if tok in path_low:
            score += 3.0
            hit = True
        count = body_low.count(tok)
        if count > 0:
            score += min(count, 8) * 1.5
            hit = True
        if hit:
            matched_tokens.append(tok)

    if score <= 0:
        return None

    # Slight boost for distilled writing-ready layers over raw dumps
    if rel_path.startswith(("wiki/cards/", "wiki/cases/", "wiki/quotes/", "wiki/concepts/")):
        score *= 1.25
    elif rel_path.startswith("wiki/studies/"):
        score *= 1.1

    # Extract best matching snippets
    snippets: List[str] = []
    for line in body.splitlines():
        clean = line.strip()
        if not clean or clean.startswith("#"):
            continue
        low = clean.lower()
        if any(tok in low for tok in matched_tokens[:6]):
            snippets.append(clean[:220])
            if len(snippets) >= 3:
                break
    if not snippets:
        for line in body.splitlines():
            clean = line.strip()
            if clean and not clean.startswith("#"):
                snippets.append(clean[:220])
                if len(snippets) >= 2:
                    break

    return {
        "path": rel_path,
        "abs_path": str(path),
        "title": title,
        "type": str(meta.get("type") or rel_path.split("/", 1)[0]),
        "date": str(meta.get("date") or ""),
        "tags": tags if isinstance(tags, list) else [tags_str],
        "source_ref": normalize_source_refs(meta),
        "source_url": str(meta.get("source_url") or ""),
        "score": round(score, 2),
        "matched_tokens": matched_tokens[:10],
        "snippets": snippets,
    }


def cmd_init(args: argparse.Namespace) -> int:
    vault = resolve_vault(args.vault)
    dirs = [
        vault / "raw",
        vault / "wiki" / "studies",
        vault / "wiki" / "cards",
        vault / "wiki" / "concepts",
        vault / "wiki" / "cases",
        vault / "wiki" / "quotes",
        vault / "voice",
        vault / "drafts",
    ]
    created: List[str] = []
    for d in dirs:
        if not d.exists():
            d.mkdir(parents=True, exist_ok=True)
            created.append(str(d.relative_to(vault)))

    index_file = vault / "index.md"
    if not index_file.exists():
        index_file.write_text(
            "# 知识库总索引（KnowledgeVault）\n\n"
            "记录学过的每一篇文章与视频，按概念检索、复用自检卡，并为内容创作与长文写作提供可溯源弹药。\n\n"
            "## 已学清单\n\n"
            "| 日期 | 标题 | 媒介 | 模式 | 核心概念标签 | 原文 / 笔记 / 卡片 | 跨篇关联 |\n"
            "|---|---|---|---|---|---|---|\n\n"
            "## 概念地图（随学习持续生长）\n\n"
            "- （随着新笔记沉淀，使用 `[[概念名]]` 持续更新）\n",
            encoding="utf-8",
        )
        created.append("index.md")

    agents_file = vault / "AGENTS.md"
    if not agents_file.exists():
        agents_file.write_text(
            "# KnowledgeVault · 本地第二大脑规则\n\n"
            "本目录是纯本地个人知识库（兼容 Obsidian 打开），遵循「raw 只读真值 + wiki 派生复利 + source_ref 强制溯源」。\n\n"
            "## 核心铁律\n\n"
            "1. `raw/` 存放无损原始资料（文章、X 帖、视频字幕），只增不改。\n"
            "2. `wiki/` 下所有笔记与卡片必须包含 YAML frontmatter 与有效的 `source_ref`。\n"
            "3. 内容创作 / 长文写作调用本库素材时，严禁编造未在 `raw/` 出现的数据与案例。\n"
            "4. 遇到跨篇观点冲突时，在 `wiki/concepts/` 并排呈现各方前提与出处，不静默覆盖。\n",
            encoding="utf-8",
        )
        created.append("AGENTS.md")

    print(json.dumps({"ok": True, "vault": str(vault), "created": created}, ensure_ascii=False, indent=2))
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    vault = resolve_vault(args.vault)
    counts = {
        "raw": len(iter_markdown_files(vault, ("raw",))),
        "studies": len(iter_markdown_files(vault, ("wiki/studies",))),
        "cards": len(iter_markdown_files(vault, ("wiki/cards",))),
        "concepts": len(iter_markdown_files(vault, ("wiki/concepts",))),
        "cases": len(iter_markdown_files(vault, ("wiki/cases",))),
        "quotes": len(iter_markdown_files(vault, ("wiki/quotes",))),
        "voice": len(iter_markdown_files(vault, ("voice",))),
        "drafts": len(iter_markdown_files(vault, ("drafts",))),
    }
    print(json.dumps({"ok": True, "vault": str(vault), "counts": counts}, ensure_ascii=False, indent=2))
    return 0


def cmd_search(args: argparse.Namespace) -> int:
    vault = resolve_vault(args.vault)
    rel_dirs = TYPE_TO_DIR.get(args.type, TYPE_TO_DIR["all"])
    tokens = tokenize_query(args.query)
    hits: List[Dict[str, Any]] = []
    for path in iter_markdown_files(vault, rel_dirs):
        res = score_document(path, vault, args.query, tokens)
        if res:
            hits.append(res)
    hits.sort(key=lambda x: x["score"], reverse=True)
    hits = hits[: args.top]
    print(
        json.dumps(
            {
                "ok": True,
                "vault": str(vault),
                "query": args.query,
                "type": args.type,
                "total_hits": len(hits),
                "results": hits,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def cmd_lint(args: argparse.Namespace) -> int:
    vault = resolve_vault(args.vault)
    all_md = list(vault.rglob("*.md"))
    known_stems = {p.stem.lower() for p in all_md}
    known_rel_no_ext = {str(p.relative_to(vault).with_suffix("")).lower() for p in all_md}

    missing_frontmatter: List[str] = []
    missing_source_ref: List[str] = []
    broken_source_refs: List[Dict[str, str]] = []
    broken_wikilinks: List[Dict[str, str]] = []
    referenced_raws = set()

    wiki_files = iter_markdown_files(vault, TYPE_TO_DIR["wiki"])
    for p in wiki_files:
        rel = str(p.relative_to(vault))
        text = p.read_text(encoding="utf-8", errors="replace")
        meta, body = parse_frontmatter(text)
        if not meta:
            missing_frontmatter.append(rel)
        refs = normalize_source_refs(meta)
        if not refs:
            missing_source_ref.append(rel)
        else:
            for r in refs:
                target = (vault / r).resolve()
                if not target.exists():
                    broken_source_refs.append({"file": rel, "source_ref": r})
                else:
                    try:
                        referenced_raws.add(str(target.relative_to(vault)))
                    except ValueError:
                        pass
        for link in extract_wikilinks(body):
            norm = link.lower()
            if norm not in known_stems and norm not in known_rel_no_ext:
                broken_wikilinks.append({"file": rel, "target": link})

    # Also check references from index.md
    index_path = vault / "index.md"
    index_text = index_path.read_text(encoding="utf-8", errors="replace") if index_path.exists() else ""

    orphan_raws: List[str] = []
    for raw_file in iter_markdown_files(vault, ("raw",)):
        rel = str(raw_file.relative_to(vault))
        if rel not in referenced_raws and raw_file.name not in index_text:
            orphan_raws.append(rel)

    issues_total = (
        len(missing_frontmatter)
        + len(missing_source_ref)
        + len(broken_source_refs)
        + len(broken_wikilinks)
        + len(orphan_raws)
    )
    print(
        json.dumps(
            {
                "ok": issues_total == 0,
                "vault": str(vault),
                "wiki_files_checked": len(wiki_files),
                "issues_total": issues_total,
                "missing_frontmatter": missing_frontmatter,
                "missing_source_ref": missing_source_ref,
                "broken_source_refs": broken_source_refs,
                "broken_wikilinks": broken_wikilinks,
                "orphan_raws": orphan_raws,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def cmd_brief(args: argparse.Namespace) -> int:
    vault = resolve_vault(args.vault)
    tokens = tokenize_query(args.query)
    hits: List[Dict[str, Any]] = []
    for path in iter_markdown_files(vault, TYPE_TO_DIR["wiki"]):
        res = score_document(path, vault, args.query, tokens)
        if res:
            hits.append(res)
    hits.sort(key=lambda x: x["score"], reverse=True)
    hits = hits[: args.top]

    today = datetime.now().strftime("%Y-%m-%d")
    lines = [
        f"# 知识库供稿简报（Writing Fact-Base Brief）：{args.query}",
        "",
        f"- 生成日期：{today}",
        f"- 知识库路径：`{vault}`",
        f"- 命中条目数：{len(hits)}",
        "",
        "> **防幻觉门禁**：以下条目均来自本地 KnowledgeVault。写作引用时请务必核对 `source_ref` 原文；若某论点在下方未找到支撑，请标记 `【库里暂无一手素材，待补】`，严禁脑补数据。",
        "",
    ]

    if not hits:
        lines += [
            "## 检索结果",
            "",
            f"- 当前知识库中未检索到与「{args.query}」直接相关的卡片或笔记。",
            "- 建议先用 `deep-learn` 精学 1–3 篇相关一手文章/视频，再重新生成供稿简报。",
            "",
        ]
    else:
        lines.append("## 命中的可溯源素材")
        lines.append("")
        for idx, h in enumerate(hits, 1):
            refs = ", ".join(f"`{r}`" for r in h["source_ref"]) if h["source_ref"] else "⚠️ 缺少 source_ref"
            tags = " ".join(f"`{t}`" for t in h["tags"]) if h["tags"] else ""
            lines.append(f"### {idx}. [{h['title']}](file://{h['abs_path']})")
            lines.append(f"- **类型**：`{h['type']}` | **路径**：`{h['path']}` | **匹配分**：{h['score']}")
            lines.append(f"- **原始溯源（source_ref）**：{refs}")
            if h["source_url"]:
                lines.append(f"- **原始链接**：{h['source_url']}")
            if tags:
                lines.append(f"- **标签**：{tags}")
            if h["snippets"]:
                lines.append("- **关键摘录**：")
                for s in h["snippets"]:
                    lines.append(f"  - {s}")
            lines.append("")

    # Attach voice files list if available
    voice_files = iter_markdown_files(vault, ("voice",))
    if voice_files:
        lines.append("## 个人风格与禁用词参考（`voice/`）")
        lines.append("")
        for vf in voice_files:
            lines.append(f"- [{vf.name}](file://{vf})")
        lines.append("")

    md = "\n".join(lines)
    if args.output:
        out = Path(args.output).expanduser()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(md, encoding="utf-8")
        print(json.dumps({"ok": True, "output": str(out.resolve()), "hits": len(hits)}, ensure_ascii=False, indent=2))
    else:
        print(md)
    return 0


def main() -> int:
    vault_parent = argparse.ArgumentParser(add_help=False)
    vault_parent.add_argument(
        "--vault",
        default=argparse.SUPPRESS,
        help="Vault root path (defaults to $KB_VAULT_PATH or ~/KnowledgeVault)",
    )

    parser = argparse.ArgumentParser(description="KnowledgeVault (LLM Wiki) CLI tool.", parents=[vault_parent])
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", parents=[vault_parent], help="Initialize KnowledgeVault folder structure")
    p_init.set_defaults(func=cmd_init)

    p_stats = sub.add_parser("stats", parents=[vault_parent], help="Show vault item counts")
    p_stats.set_defaults(func=cmd_stats)

    p_search = sub.add_parser("search", parents=[vault_parent], help="Search across the vault (CJK + English friendly)")
    p_search.add_argument("--query", required=True, help="Search keywords or question")
    p_search.add_argument("--type", default="all", choices=sorted(TYPE_TO_DIR.keys()), help="Layer filter")
    p_search.add_argument("--top", type=int, default=10, help="Max results")
    p_search.set_defaults(func=cmd_search)

    p_lint = sub.add_parser("lint", parents=[vault_parent], help="Check frontmatter, source_ref integrity, wikilinks, and orphan raws")
    p_lint.set_defaults(func=cmd_lint)

    p_brief = sub.add_parser("brief", parents=[vault_parent], help="Generate a grounded writing research brief from the vault")
    p_brief.add_argument("--query", required=True, help="Topic or angle to research")
    p_brief.add_argument("--top", type=int, default=8, help="Max source cards to include")
    p_brief.add_argument("--output", help="Optional output Markdown path (prints to stdout if omitted)")
    p_brief.set_defaults(func=cmd_brief)

    args = parser.parse_args()
    if not hasattr(args, "vault"):
        args.vault = None
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
