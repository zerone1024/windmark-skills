#!/usr/bin/env python3
"""
Fetch video metadata, chapters, and timestamped subtitles (YouTube, Bilibili, X, etc.)
using yt-dlp, and export a clean Markdown source document for deep learning.
"""

import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


DEFAULT_SUB_LANGS = "zh-Hans,zh-CN,zh,zh-Hant,ai-zh,en,en-US,en-GB"


def find_yt_dlp() -> Optional[str]:
    found = shutil.which("yt-dlp")
    if found:
        return found
    candidate = Path.home() / ".local" / "bin" / "yt-dlp"
    if candidate.exists() and os.access(candidate, os.X_OK):
        return str(candidate)
    return None


def detect_platform(url: str, extractor: str = "") -> str:
    lower = (url + " " + extractor).lower()
    if "youtube" in lower or "youtu.be" in lower:
        return "youtube"
    if "bilibili" in lower or "b23.tv" in lower:
        return "bilibili"
    if "x.com" in lower or "twitter.com" in lower or "twitter" in lower:
        return "x"
    return re.sub(r"[^a-z0-9]+", "-", (extractor or "video").lower()).strip("-") or "video"


def format_timestamp(seconds: Optional[float]) -> str:
    if seconds is None:
        return "00:00"
    total = max(0, int(round(float(seconds))))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def parse_vtt_or_srt_time(ts: str) -> float:
    ts = ts.strip().replace(",", ".")
    parts = ts.split(":")
    if len(parts) == 3:
        h, m, s = parts
        return int(h) * 3600 + int(m) * 60 + float(s)
    if len(parts) == 2:
        m, s = parts
        return int(m) * 60 + float(s)
    return 0.0


def clean_caption_text(text: str) -> str:
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def dedupe_rolling_cues(cues: List[Tuple[float, str]]) -> List[Tuple[float, str]]:
    """Collapse rolling/duplicated auto-caption lines common in YouTube VTT."""
    cleaned: List[Tuple[float, str]] = []
    for start, raw_text in cues:
        text = clean_caption_text(raw_text)
        if not text:
            continue
        if not cleaned:
            cleaned.append((start, text))
            continue
        prev_start, prev_text = cleaned[-1]
        if text == prev_text:
            continue
        # Rolling caption: current line extends previous line within short window
        if text.startswith(prev_text) and (start - prev_start) <= 8.0:
            cleaned[-1] = (prev_start, text)
            continue
        # Reverse containment (duplicate fragment)
        if prev_text.endswith(text) and (start - prev_start) <= 5.0:
            continue
        # Partial overlap suffix/prefix trim
        overlap = 0
        max_check = min(len(prev_text), len(text))
        for k in range(max_check, 12, -1):
            if prev_text.endswith(text[:k]):
                overlap = k
                break
        if overlap > 0:
            remainder = text[overlap:].strip()
            if remainder:
                cleaned.append((start, remainder))
        else:
            cleaned.append((start, text))
    return cleaned


def parse_vtt_srt(path: Path) -> List[Tuple[float, str]]:
    content = path.read_text(encoding="utf-8", errors="replace")
    lines = content.splitlines()
    cues: List[Tuple[float, str]] = []
    time_re = re.compile(
        r"(?P<start>(?:\d{1,2}:)?\d{2}:\d{2}[.,]\d{3})\s*-->\s*(?P<end>(?:\d{1,2}:)?\d{2}:\d{2}[.,]\d{3})"
    )
    i = 0
    while i < len(lines):
        m = time_re.search(lines[i])
        if m:
            start = parse_vtt_or_srt_time(m.group("start"))
            i += 1
            buf: List[str] = []
            while i < len(lines) and lines[i].strip() != "":
                buf.append(lines[i])
                i += 1
            text = " ".join(buf)
            if text.strip():
                cues.append((start, text))
        else:
            i += 1
    return dedupe_rolling_cues(cues)


def parse_json3(path: Path) -> List[Tuple[float, str]]:
    data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    cues: List[Tuple[float, str]] = []
    if isinstance(data, dict) and "events" in data:
        for ev in data.get("events", []):
            segs = ev.get("segs")
            if not segs:
                continue
            start_ms = ev.get("tStartMs", 0)
            text = "".join(seg.get("utf8", "") for seg in segs)
            text = clean_caption_text(text)
            if text:
                cues.append((start_ms / 1000.0, text))
    elif isinstance(data, dict) and "body" in data:
        # Bilibili JSON subtitle format
        for item in data.get("body", []):
            start = float(item.get("from", 0.0))
            text = clean_caption_text(str(item.get("content", "")))
            if text:
                cues.append((start, text))
    return dedupe_rolling_cues(cues)


def parse_xml_sub(path: Path) -> List[Tuple[float, str]]:
    cues: List[Tuple[float, str]] = []
    try:
        root = ET.fromstring(path.read_text(encoding="utf-8", errors="replace"))
        for elem in root.iter():
            tag = elem.tag.split("}")[-1].lower()
            if tag in ("text", "p") and elem.text:
                start_raw = elem.attrib.get("start") or elem.attrib.get("t") or "0"
                start = float(start_raw)
                if tag == "p" and start > 10000:
                    start = start / 1000.0
                text = clean_caption_text(elem.text)
                if text:
                    cues.append((start, text))
    except Exception:
        pass
    return dedupe_rolling_cues(cues)


def group_cues_into_paragraphs(
    cues: List[Tuple[float, str]], max_interval: float = 35.0, max_chars: int = 280
) -> List[Tuple[float, str]]:
    """Group short caption cues into readable timestamped chunks."""
    if not cues:
        return []
    grouped: List[Tuple[float, str]] = []
    cur_start, cur_parts = cues[0][0], [cues[0][1]]
    cur_len = len(cues[0][1])

    for start, text in cues[1:]:
        should_break = (
            (start - cur_start) >= max_interval
            or (cur_len + len(text)) >= max_chars
        )
        if should_break:
            grouped.append((cur_start, " ".join(cur_parts)))
            cur_start = start
            cur_parts = [text]
            cur_len = len(text)
        else:
            cur_parts.append(text)
            cur_len += len(text) + 1
    grouped.append((cur_start, " ".join(cur_parts)))
    return grouped


def choose_best_subtitle_file(sub_files: List[Path], preferred_langs: List[str]) -> Optional[Path]:
    if not sub_files:
        return None
    ext_priority = {".vtt": 0, ".srt": 1, ".json3": 2, ".json": 3, ".srv3": 4, ".xml": 5}

    def score(p: Path) -> Tuple[int, int, int]:
        name = p.name.lower()
        # Check language match order
        lang_rank = len(preferred_langs) + 1
        for idx, lang in enumerate(preferred_langs):
            if f".{lang.lower()}." in name:
                lang_rank = idx
                break
        # Prefer non-auto / non-danmaku
        is_danmaku = 1 if "danmaku" in name else 0
        ext_rank = ext_priority.get(p.suffix.lower(), 10)
        return (is_danmaku, lang_rank, ext_rank)

    ranked = sorted(sub_files, key=score)
    # Reject danmaku-only files as primary transcript
    for f in ranked:
        if "danmaku" not in f.name.lower():
            return f
    return None


def parse_subtitle_file(path: Path) -> List[Tuple[float, str]]:
    suffix = path.suffix.lower()
    if suffix in (".vtt", ".srt"):
        return parse_vtt_srt(path)
    if suffix in (".json3", ".json"):
        return parse_json3(path)
    if suffix in (".xml", ".srv3", ".ttml"):
        return parse_xml_sub(path)
    return parse_vtt_srt(path)


def run_yt_dlp(cmd: List[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def sanitize_filename(name: str) -> str:
    safe = re.sub(r"[^a-zA-Z0-9._-]+", "-", name).strip("-")
    return safe[:80] or "video"


def pick_single_best_track(
    info: Dict[str, Any], preferred_langs: List[str]
) -> Tuple[Optional[str], Optional[str], Optional[str], Optional[str]]:
    """
    Pick one best subtitle track (lang, source_type, ext, url) from yt-dlp metadata.
    Prefers manual subtitles over automatic captions, matching preferred_langs order.
    """
    ext_order = ["vtt", "srt", "json3", "json", "srv3", "ttml", "xml"]
    for source_type, key in (("manual", "subtitles"), ("auto", "automatic_captions")):
        tracks_map = info.get(key) or {}
        if not tracks_map:
            continue
        # Normalize keys for lookup
        available = [k for k in tracks_map.keys() if "danmaku" not in k.lower()]
        chosen_lang = None
        for pref in preferred_langs:
            pref_low = pref.lower()
            for avail in available:
                if avail.lower() == pref_low:
                    chosen_lang = avail
                    break
            if chosen_lang:
                break
        if not chosen_lang:
            for pref in preferred_langs:
                pref_low = pref.lower()
                for avail in available:
                    if avail.lower().startswith(pref_low + "-") or pref_low.startswith(avail.lower() + "-"):
                        chosen_lang = avail
                        break
                if chosen_lang:
                    break
        if not chosen_lang and available:
            chosen_lang = available[0]
        if chosen_lang:
            formats = tracks_map.get(chosen_lang) or []
            for ext in ext_order:
                for fmt in formats:
                    if str(fmt.get("ext", "")).lower() == ext and fmt.get("url"):
                        return chosen_lang, source_type, ext, str(fmt["url"])
            for fmt in formats:
                if fmt.get("url"):
                    return chosen_lang, source_type, str(fmt.get("ext", "vtt")).lower(), str(fmt["url"])
    return None, None, None, None


def download_subtitle_direct(url: str, dest: Path) -> bool:
    try:
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
                )
            },
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = resp.read()
        if data:
            dest.write_bytes(data)
            return True
    except Exception:
        return False
    return False


def resolve_raw_dir(vault_arg: Optional[str]) -> Path:
    vault = Path(vault_arg or os.environ.get("KB_VAULT_PATH") or (Path.home() / "KnowledgeVault")).expanduser()
    return vault / "raw"


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch video metadata & subtitles to Markdown.")
    parser.add_argument("--url", required=True, help="Video URL (YouTube, Bilibili, X, etc.)")
    parser.add_argument(
        "--vault",
        help="Local KnowledgeVault root (defaults to $KB_VAULT_PATH or ~/KnowledgeVault)",
    )
    parser.add_argument("--output", help="Output Markdown path (defaults to <vault>/raw/<platform>-<id>.md)")
    parser.add_argument(
        "--cookies-from-browser",
        help="Optional browser for cookies (e.g. chrome, safari, arc, edge, firefox)",
    )
    parser.add_argument("--lang", default=DEFAULT_SUB_LANGS, help="Preferred subtitle languages")
    parser.add_argument(
        "--download-media",
        action="store_true",
        help="If no subtitles are available, download low-bitrate audio for later transcription",
    )
    args = parser.parse_args()

    yt_dlp = find_yt_dlp()
    if not yt_dlp:
        print(
            json.dumps(
                {"ok": False, "error": "yt-dlp not found in PATH or ~/.local/bin/yt-dlp"},
                ensure_ascii=False,
            )
        )
        return 1

    base_flags = ["--no-warnings", "--no-playlist"]
    if args.cookies_from_browser:
        base_flags += ["--cookies-from-browser", args.cookies_from_browser]

    # 1. Fetch metadata JSON (single yt-dlp call)
    meta_cmd = [yt_dlp, *base_flags, "--dump-single-json", "--skip-download", args.url]
    meta_proc = run_yt_dlp(meta_cmd)
    if meta_proc.returncode != 0 or not meta_proc.stdout.strip():
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": "Failed to fetch video metadata",
                    "stderr": meta_proc.stderr.strip()[:1000],
                    "hint": "如果是 B站/X 需要登录权限，可重试并加 --cookies-from-browser chrome（或 safari）。",
                },
                ensure_ascii=False,
            )
        )
        return 1

    info: Dict[str, Any] = json.loads(meta_proc.stdout)
    platform = detect_platform(args.url, str(info.get("extractor_key") or info.get("extractor") or ""))
    video_id = sanitize_filename(str(info.get("id") or "unknown"))
    title = str(info.get("title") or info.get("fulltitle") or f"{platform}-{video_id}").strip()
    uploader = str(info.get("uploader") or info.get("channel") or info.get("uploader_id") or "未知")
    uploader_url = str(info.get("uploader_url") or info.get("channel_url") or "")
    upload_date_raw = str(info.get("upload_date") or "")
    upload_date = (
        f"{upload_date_raw[:4]}-{upload_date_raw[4:6]}-{upload_date_raw[6:8]}"
        if len(upload_date_raw) == 8
        else upload_date_raw or "未知"
    )
    duration = info.get("duration")
    webpage_url = str(info.get("webpage_url") or args.url)
    description = str(info.get("description") or "").strip()
    chapters = info.get("chapters") or []
    view_count = info.get("view_count")
    like_count = info.get("like_count")
    comment_count = info.get("comment_count")

    manual_subs = sorted((info.get("subtitles") or {}).keys())
    auto_subs = sorted((info.get("automatic_captions") or {}).keys())

    # 2. Fetch ONLY the single best subtitle track (direct URL first, yt-dlp fallback second)
    preferred_langs = [x.strip() for x in args.lang.split(",") if x.strip()]
    cues: List[Tuple[float, str]] = []
    chosen_sub_name: Optional[str] = None
    sub_stderr = ""

    picked_lang, picked_type, picked_ext, picked_url = pick_single_best_track(info, preferred_langs)

    with tempfile.TemporaryDirectory(prefix="deeplearn-sub-") as tmpdir:
        tmp_path = Path(tmpdir)
        if picked_lang and picked_url and picked_ext:
            direct_file = tmp_path / f"sub.{picked_lang}.{picked_ext}"
            if download_subtitle_direct(picked_url, direct_file):
                cues = parse_subtitle_file(direct_file)
                if cues:
                    chosen_sub_name = f"{picked_lang} ({picked_type}, {picked_ext})"

        if not cues and picked_lang:
            sub_out = str(tmp_path / "sub.%(ext)s")
            sub_flag = "--write-subs" if picked_type == "manual" else "--write-auto-subs"
            sub_cmd = [
                yt_dlp,
                *base_flags,
                "--skip-download",
                sub_flag,
                "--sub-langs",
                picked_lang,
                "--sub-format",
                "vtt/srt/json3/best",
                "-o",
                sub_out,
                args.url,
            ]
            sub_proc = run_yt_dlp(sub_cmd)
            sub_stderr = sub_proc.stderr.strip()
            sub_files = [
                p
                for p in tmp_path.iterdir()
                if p.is_file() and p.suffix.lower() in (".vtt", ".srt", ".json3", ".json", ".xml", ".srv3", ".ttml")
            ]
            chosen = choose_best_subtitle_file(sub_files, preferred_langs)
            if chosen:
                chosen_sub_name = f"{chosen.name} ({picked_type})"
                cues = parse_subtitle_file(chosen)

    grouped_cues = group_cues_into_paragraphs(cues)

    raw_dir = resolve_raw_dir(args.vault)

    # Optional audio download fallback if requested and no subtitles found
    downloaded_media_path: Optional[str] = None
    if not grouped_cues and args.download_media:
        media_dir = raw_dir / "media"
        media_dir.mkdir(parents=True, exist_ok=True)
        media_template = str(media_dir / f"{platform}-{video_id}.%(ext)s")
        dl_cmd = [
            yt_dlp,
            *base_flags,
            "-f",
            "bestaudio/worst",
            "-o",
            media_template,
            args.url,
        ]
        dl_proc = run_yt_dlp(dl_cmd)
        if dl_proc.returncode == 0:
            matches = list(media_dir.glob(f"{platform}-{video_id}.*"))
            if matches:
                downloaded_media_path = str(matches[0].resolve())

    # 3. Build output Markdown
    out_path = Path(args.output).expanduser() if args.output else raw_dir / f"{platform}-{video_id}.md"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    today = datetime.now().strftime("%Y-%m-%d")
    md_lines: List[str] = [
        f"# {title}",
        "",
        f"抓取日期：{today}。来源平台：`{platform}`（由 `yt-dlp` 抓取）。",
        "",
        "## 元信息",
        "",
        f"- 标题：{title}",
        f"- 作者/频道：{uploader}" + (f"（{uploader_url}）" if uploader_url else ""),
        f"- 发布时间：{upload_date}",
        f"- 时长：{format_timestamp(duration)}",
        f"- 原始链接：{webpage_url}",
    ]
    stats_parts = []
    if view_count is not None:
        stats_parts.append(f"播放 {view_count:,}")
    if like_count is not None:
        stats_parts.append(f"赞 {like_count:,}")
    if comment_count is not None:
        stats_parts.append(f"评论 {comment_count:,}")
    if stats_parts:
        md_lines.append(f"- 互动数据：{'；'.join(stats_parts)}")
    md_lines.append(
        f"- 字幕轨道（人工）：{', '.join(manual_subs) if manual_subs else '无'}"
    )
    md_lines.append(
        f"- 字幕轨道（自动/AI）：{', '.join(auto_subs[:15]) if auto_subs else '无'}"
    )
    md_lines.append(f"- 实际采用字幕文件：`{chosen_sub_name or '未获取到字幕'}`")
    md_lines.append("")

    if chapters:
        md_lines.append("## 章节时间轴")
        md_lines.append("")
        for ch in chapters:
            st = format_timestamp(ch.get("start_time"))
            ctitle = str(ch.get("title") or "").strip()
            md_lines.append(f"- `[{st}]` {ctitle}")
        md_lines.append("")

    if description:
        md_lines.append("## 视频简介")
        md_lines.append("")
        md_lines.append(description)
        md_lines.append("")

    md_lines.append("## 带时间戳字幕转录")
    md_lines.append("")
    if grouped_cues:
        for start, text in grouped_cues:
            ts = format_timestamp(start)
            md_lines.append(f"- `[{ts}]` {text}")
    else:
        md_lines.append("> ⚠️ 本次未抓取到可用字幕。")
        if platform == "bilibili" and not args.cookies_from_browser:
            md_lines.append("> 提示：B站 AI 字幕通常需要登录态，可尝试追加 `--cookies-from-browser chrome`（或 `safari`）重试。")
        elif platform == "x":
            md_lines.append("> 提示：X 视频大多无内嵌字幕轨道，建议结合 Grok 4.7 拉取原帖正文与讨论，或下载音视频进行转写。")
        if downloaded_media_path:
            md_lines.append(f"> 已下载音频/媒体文件供后续转写：`{downloaded_media_path}`")
    md_lines.append("")

    md_lines.append("## 抓取状态与注意事项")
    md_lines.append("")
    md_lines.append("- 本文件仅包含元数据、章节与文字字幕，**不包含画面中的 PPT、代码细节或剪辑演示**。")
    md_lines.append("- 涉及实操演示、图表或画面信息时，请结合时间戳回看原视频。")
    if sub_stderr and not grouped_cues:
        md_lines.append(f"- 抓取日志摘要：`{sub_stderr[:300]}`")
    md_lines.append("")

    out_path.write_text("\n".join(md_lines), encoding="utf-8")

    result = {
        "ok": True,
        "output_path": str(out_path.resolve()),
        "platform": platform,
        "video_id": video_id,
        "title": title,
        "uploader": uploader,
        "duration": format_timestamp(duration),
        "chapters_count": len(chapters),
        "has_subtitles": bool(grouped_cues),
        "transcript_chunks": len(grouped_cues),
        "chosen_subtitle": chosen_sub_name,
        "manual_sub_langs": manual_subs,
        "auto_sub_langs_sample": auto_subs[:15],
        "downloaded_media_path": downloaded_media_path,
        "needs_fallback": not bool(grouped_cues),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
