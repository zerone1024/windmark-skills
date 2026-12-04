#!/usr/bin/env python3
"""
Lightweight web article fetcher (Python 3 stdlib only).
Fetches an HTML article, strips boilerplate, and writes clean Markdown to sources/.
If the target page is heavily JS-rendered or blocks simple requests, exits with a structured
JSON hint so the agent can fall back to Paseo browser tools or Grok.
"""

import argparse
import hashlib
import html
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import List, Optional, Tuple


SKIP_TAGS = {"script", "style", "noscript", "svg", "iframe", "nav", "footer", "aside", "form", "button"}
HEADING_MAP = {"h1": "#", "h2": "##", "h3": "###", "h4": "####", "h5": "#####", "h6": "######"}


class ArticleHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title: str = ""
        self.description: str = ""
        self.in_title = False
        self.skip_depth = 0
        self.in_pre = False
        self.in_article = False
        self.has_article_tag = False
        self.article_blocks: List[str] = []
        self.body_blocks: List[str] = []
        self.cur_buf: List[str] = []
        self.cur_prefix: str = ""
        self.cur_href: Optional[str] = None
        self.link_buf: List[str] = []

    def _target(self) -> List[str]:
        return self.article_blocks if self.in_article else self.body_blocks

    def _flush(self) -> None:
        text = "".join(self.cur_buf)
        if not self.in_pre:
            text = re.sub(r"\s+", " ", text).strip()
        else:
            text = text.strip("\n")
        if text:
            if self.in_pre:
                self._target().append(f"```\n{text}\n```")
            elif self.cur_prefix:
                self._target().append(f"{self.cur_prefix}{text}")
            else:
                self._target().append(text)
        self.cur_buf = []
        self.cur_prefix = ""

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        tag = tag.lower()
        attr_dict = {k.lower(): (v or "") for k, v in attrs}

        if tag == "title":
            self.in_title = True
            return
        if tag == "meta":
            name = attr_dict.get("name", "").lower() or attr_dict.get("property", "").lower()
            if name in ("description", "og:description") and not self.description:
                self.description = attr_dict.get("content", "").strip()
            if name == "og:title" and not self.title:
                self.title = attr_dict.get("content", "").strip()
            return

        if tag in SKIP_TAGS:
            self.skip_depth += 1
            return
        if self.skip_depth > 0:
            return

        if tag in ("article", "main"):
            self._flush()
            self.in_article = True
            self.has_article_tag = True
            return

        if tag in HEADING_MAP:
            self._flush()
            self.cur_prefix = f"{HEADING_MAP[tag]} "
        elif tag == "li":
            self._flush()
            self.cur_prefix = "- "
        elif tag == "blockquote":
            self._flush()
            self.cur_prefix = "> "
        elif tag == "pre":
            self._flush()
            self.in_pre = True
        elif tag in ("p", "div", "section"):
            self._flush()
        elif tag == "br":
            self.cur_buf.append("\n")
        elif tag == "a":
            href = attr_dict.get("href", "").strip()
            if href.startswith(("http://", "https://")):
                self.cur_href = href
                self.link_buf = []

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag == "title":
            self.in_title = False
            return
        if tag in SKIP_TAGS:
            if self.skip_depth > 0:
                self.skip_depth -= 1
            return
        if self.skip_depth > 0:
            return

        if tag in ("article", "main"):
            self._flush()
            self.in_article = False
            return

        if tag == "a" and self.cur_href:
            label = re.sub(r"\s+", " ", "".join(self.link_buf)).strip()
            if label:
                self.cur_buf.append(f"[{label}]({self.cur_href})")
            self.cur_href = None
            self.link_buf = []
            return

        if tag == "pre":
            self._flush()
            self.in_pre = False
        elif tag in HEADING_MAP or tag in ("p", "li", "blockquote", "div", "section"):
            self._flush()

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title += data
            return
        if self.skip_depth > 0:
            return
        if self.cur_href is not None:
            self.link_buf.append(data)
        else:
            self.cur_buf.append(data)


def slugify_url(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    host = re.sub(r"^www\.", "", parsed.netloc)
    tail = parsed.path.strip("/").split("/")[-1] if parsed.path.strip("/") else "index"
    base = re.sub(r"[^a-zA-Z0-9-]+", "-", f"{host}-{tail}").strip("-").lower()
    short_hash = hashlib.sha1(url.encode("utf-8")).hexdigest()[:6]
    return f"{base[:50]}-{short_hash}"


def resolve_raw_dir(vault_arg: Optional[str]) -> Path:
    vault = Path(vault_arg or os.environ.get("KB_VAULT_PATH") or (Path.home() / "KnowledgeVault")).expanduser()
    return vault / "raw"


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch a web article to Markdown.")
    parser.add_argument("--url", required=True, help="Article URL")
    parser.add_argument(
        "--vault",
        help="Local KnowledgeVault root (defaults to $KB_VAULT_PATH or ~/KnowledgeVault)",
    )
    parser.add_argument("--output", help="Output Markdown path (defaults to <vault>/raw/web-<slug>.md)")
    args = parser.parse_args()

    req = urllib.request.Request(
        args.url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read()
            charset = resp.headers.get_content_charset() or "utf-8"
            html_text = raw.decode(charset, errors="replace")
    except Exception as exc:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": f"HTTP fetch failed: {exc}",
                    "needs_browser_fallback": True,
                },
                ensure_ascii=False,
            )
        )
        return 1

    p = ArticleHTMLParser()
    p.feed(html_text)
    p._flush()

    blocks = p.article_blocks if (p.has_article_tag and len("\n".join(p.article_blocks)) >= 300) else p.body_blocks
    body = "\n\n".join(blocks).strip()
    title = re.sub(r"\s+", " ", html.unescape(p.title)).strip() or args.url

    if len(body) < 250:
        print(
            json.dumps(
                {
                    "ok": False,
                    "title": title,
                    "extracted_chars": len(body),
                    "error": "Extracted content too short (likely JS-rendered or paywalled).",
                    "needs_browser_fallback": True,
                },
                ensure_ascii=False,
            )
        )
        return 1

    raw_dir = resolve_raw_dir(args.vault)
    out_path = Path(args.output).expanduser() if args.output else raw_dir / f"web-{slugify_url(args.url)}.md"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    today = datetime.now().strftime("%Y-%m-%d")
    md_lines = [
        f"# {title}",
        "",
        f"抓取日期：{today}。来源链接：{args.url}",
        "",
    ]
    if p.description:
        md_lines += [f"> 摘要：{p.description}", ""]
    md_lines += ["## 正文", "", body, ""]
    out_path.write_text("\n".join(md_lines), encoding="utf-8")

    print(
        json.dumps(
            {
                "ok": True,
                "output_path": str(out_path.resolve()),
                "title": title,
                "extracted_chars": len(body),
                "needs_browser_fallback": False,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
