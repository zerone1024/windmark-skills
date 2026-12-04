#!/usr/bin/env python3
"""
Deterministic auditor & local linker for an Agent Skills repository.
Pure Python 3 stdlib (zero external dependencies).
Auto-detects the skills repository root via symlink resolution or $SKILLS_REPO_PATH.
"""

import argparse
import json
import os
import py_compile
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


# Patterns that should never appear in a public open-source skill repository
SECRET_PATTERNS: List[Tuple[str, re.Pattern]] = [
    ("openai_or_api_key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")),
    ("github_pat", re.compile(r"\b(?:ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{30,}\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[0-9A-Za-z-]{10,}\b")),
    ("private_key_header", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
]

# Detect hardcoded personal home directories (allow generic placeholders like <user> or ellipsis ...)
HOME_PATH_RE = re.compile(
    r"(?:/Users/|/home/|C:\\Users\\)([A-Za-z0-9][A-Za-z0-9._-]*)",
)
ALLOWED_USER_PLACEHOLDERS = {
    "user",
    "username",
    "yourname",
    "your-user",
    "your_username",
    "alice",
    "bob",
    "example",
}

TEXT_EXTENSIONS = {".md", ".py", ".sh", ".js", ".ts", ".json", ".yaml", ".yml", ".toml", ".txt"}


def resolve_repo(repo_arg: Optional[str]) -> Path:
    if repo_arg:
        return Path(repo_arg).expanduser().resolve()
    env_repo = os.environ.get("SKILLS_REPO_PATH")
    if env_repo:
        return Path(env_repo).expanduser().resolve()
    # Auto-detect from resolved script path: <repo>/skills/skill-ship/scripts/ship_skill.py
    resolved = Path(__file__).resolve()
    for parent in resolved.parents:
        if (parent / "skills").is_dir() and (parent / ".git").exists():
            return parent
    return resolved.parents[3]


def parse_frontmatter(text: str) -> Tuple[Dict[str, str], str]:
    if not text.startswith("---\n") and not text.startswith("---\r\n"):
        return {}, text
    m = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n?", text, flags=re.DOTALL)
    if not m:
        return {}, text
    raw = m.group(1)
    body = text[m.end() :]
    meta: Dict[str, str] = {}
    current_key: Optional[str] = None
    buf: List[str] = []

    def flush() -> None:
        nonlocal current_key, buf
        if current_key is not None:
            meta[current_key] = " ".join(x.strip() for x in buf if x.strip()).strip()
        current_key = None
        buf = []

    for line in raw.splitlines():
        if not line.strip() or line.strip().startswith("#"):
            continue
        if line.startswith((" ", "\t")) and current_key is not None:
            buf.append(line.strip())
            continue
        flush()
        if ":" in line:
            k, v = line.split(":", 1)
            k = k.strip()
            v = v.strip()
            if v in (">", ">-", "|", "|-", ""):
                current_key = k
                buf = []
            else:
                meta[k] = v.strip('"').strip("'")
    flush()
    return meta, body


def audit_single_skill(repo: Path, skill_dir: Path, readme_text: str) -> Dict[str, Any]:
    name = skill_dir.name
    errors: List[str] = []
    warnings: List[str] = []

    if not re.match(r"^[a-z0-9][a-z0-9-]*$", name):
        errors.append(f"Skill directory name '{name}' should use lowercase alphanumeric and hyphens only.")

    skill_md = skill_dir / "SKILL.md"
    if not skill_md.exists():
        errors.append("Missing required SKILL.md.")
    else:
        content = skill_md.read_text(encoding="utf-8", errors="replace")
        meta, _ = parse_frontmatter(content)
        if not meta:
            errors.append("SKILL.md is missing valid YAML frontmatter.")
        else:
            fm_name = meta.get("name", "")
            fm_desc = meta.get("description", "")
            if fm_name != name:
                errors.append(f"SKILL.md frontmatter name ('{fm_name}') does not match directory name ('{name}').")
            if len(fm_desc) < 20:
                warnings.append("SKILL.md description is very short; add clearer trigger guidance.")
        line_count = len(content.splitlines())
        if line_count > 250:
            warnings.append(f"SKILL.md has {line_count} lines (>250); consider offloading details to references/.")

    if readme_text and name not in readme_text:
        warnings.append(f"Skill '{name}' is not mentioned in root README.md.")

    # Scan files inside skill directory
    for f in sorted(skill_dir.rglob("*")):
        if not f.is_file():
            continue
        if "__pycache__" in f.parts or f.name == ".DS_Store":
            warnings.append(f"Junk file found: {f.relative_to(repo)}")
            continue

        rel = str(f.relative_to(repo))
        if f.suffix.lower() in TEXT_EXTENSIONS:
            txt = f.read_text(encoding="utf-8", errors="replace")
            for idx, line in enumerate(txt.splitlines(), 1):
                for label, pat in SECRET_PATTERNS:
                    if pat.search(line):
                        errors.append(f"Potential secret ({label}) in {rel}:{idx}")
                for hm in HOME_PATH_RE.finditer(line):
                    user_seg = hm.group(1)
                    # Skip regex definitions inside audit scripts themselves
                    if f.name == "ship_skill.py" and "HOME_PATH_RE" in line:
                        continue
                    if user_seg.lower() not in ALLOWED_USER_PLACEHOLDERS:
                        errors.append(f"Hardcoded user path ('{hm.group(0)}') in {rel}:{idx}")

        # Validate scripts
        if "scripts" in f.relative_to(skill_dir).parts:
            if f.suffix == ".py":
                try:
                    py_compile.compile(str(f), doraise=True)
                except py_compile.PyCompileError as exc:
                    errors.append(f"Python syntax error in {rel}: {exc.msg}")
                if not os.access(f, os.X_OK):
                    warnings.append(f"Script is not executable (+x): {rel}")
            elif f.suffix == ".sh":
                proc = subprocess.run(["bash", "-n", str(f)], capture_output=True, text=True, check=False)
                if proc.returncode != 0:
                    errors.append(f"Shell syntax error in {rel}: {proc.stderr.strip()}")
                if not os.access(f, os.X_OK):
                    warnings.append(f"Script is not executable (+x): {rel}")

    return {
        "skill": name,
        "ok": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
    }


def cmd_audit(args: argparse.Namespace) -> int:
    repo = resolve_repo(args.repo)
    skills_root = repo / "skills"
    if not skills_root.is_dir():
        print(json.dumps({"ok": False, "error": f"skills/ directory not found in {repo}"}, ensure_ascii=False, indent=2))
        return 1

    readme_path = repo / "README.md"
    readme_text = readme_path.read_text(encoding="utf-8", errors="replace") if readme_path.exists() else ""

    if args.skill:
        target = skills_root / args.skill
        if not target.is_dir():
            print(json.dumps({"ok": False, "error": f"Skill not found: {target}"}, ensure_ascii=False, indent=2))
            return 1
        targets = [target]
    else:
        targets = sorted(p for p in skills_root.iterdir() if p.is_dir() and not p.name.startswith("."))

    results = [audit_single_skill(repo, t, readme_text) for t in targets]
    all_ok = all(r["ok"] for r in results)
    print(
        json.dumps(
            {
                "ok": all_ok,
                "repo": str(repo),
                "skills_checked": len(results),
                "results": results,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if all_ok else 1


def cmd_link(args: argparse.Namespace) -> int:
    repo = resolve_repo(args.repo)
    installer = repo / "scripts" / "install-local.sh"
    if not installer.exists():
        print(json.dumps({"ok": False, "error": f"Installer not found: {installer}"}, ensure_ascii=False, indent=2))
        return 1
    proc = subprocess.run(["bash", str(installer)], capture_output=True, text=True, check=False)
    print(
        json.dumps(
            {
                "ok": proc.returncode == 0,
                "repo": str(repo),
                "stdout": proc.stdout.strip().splitlines(),
                "stderr": proc.stderr.strip(),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return proc.returncode


def cmd_status(args: argparse.Namespace) -> int:
    repo = resolve_repo(args.repo)
    skills_root = repo / "skills"
    skills = sorted(p.name for p in skills_root.iterdir() if p.is_dir() and not p.name.startswith(".")) if skills_root.is_dir() else []

    global_dirs = [
        Path.home() / ".agents" / "skills",
        Path.home() / ".gemini" / "config" / "skills",
        Path.home() / ".claude" / "skills",
    ]
    link_map: Dict[str, Dict[str, bool]] = {}
    for s in skills:
        expected = (skills_root / s).resolve()
        link_map[s] = {}
        for gd in global_dirs:
            lp = gd / s
            link_map[s][str(gd).replace(str(Path.home()), "~")] = lp.exists() and lp.resolve() == expected

    git_proc = subprocess.run(["git", "-C", str(repo), "status", "-sb"], capture_output=True, text=True, check=False)
    print(
        json.dumps(
            {
                "ok": True,
                "repo": str(repo),
                "skills": skills,
                "global_links": link_map,
                "git_status": git_proc.stdout.strip().splitlines(),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def main() -> int:
    repo_parent = argparse.ArgumentParser(add_help=False)
    repo_parent.add_argument(
        "--repo",
        default=argparse.SUPPRESS,
        help="Skills repository root (defaults to auto-detect or $SKILLS_REPO_PATH)",
    )

    parser = argparse.ArgumentParser(description="Audit, link, and inspect Agent Skills repository.", parents=[repo_parent])
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_audit = sub.add_parser("audit", parents=[repo_parent], help="Audit one skill or all skills for hygiene and secrets")
    p_audit.add_argument("--skill", help="Optional single skill name to audit (audits all if omitted)")
    p_audit.set_defaults(func=cmd_audit)

    p_link = sub.add_parser("link", parents=[repo_parent], help="Run scripts/install-local.sh to refresh global symlinks")
    p_link.set_defaults(func=cmd_link)

    p_status = sub.add_parser("status", parents=[repo_parent], help="Inspect skills, global symlink health, and git status")
    p_status.set_defaults(func=cmd_status)

    args = parser.parse_args()
    if not hasattr(args, "repo"):
        args.repo = None
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
