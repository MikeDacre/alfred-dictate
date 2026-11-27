#!/usr/bin/env python3
"""content-guard.py — PreToolUse (Bash) hook for writing-type projects.

The writing rulebook says no edit to the user's prose without being asked,
and migrate.py puts Edit()/Write() ask rules on content.dirs — but Bash(*) is
allowed, so `rm`, `mv`, `sed -i` or a `>` redirect reached the prose
unprompted (Ansetl had to hand-roll a guard in settings.local.json,
2026-10-04). This closes that hole: a shell command that would modify a path
under content.dirs gets permissionDecision "ask", so Mike sees it first.

content.dirs "." means the vault root IS the content: prose is then any
*.md outside the kit's own CLAUDE/, .claude/, .git/ and .backups/.

Recognised writers: rm rmdir mv cp(dest) ln(dest) tee truncate touch dd(of=),
sed/perl -i, redirects (> >>), git rm|mv|restore|checkout -- <paths>|clean|stash.
Opaque interpreters (python -c, bash -c) are not parsed. Not a writing
project, or anything unparseable: silent allow. Always exits 0.
python3 standard library only.
"""
from __future__ import annotations

import fnmatch
import json
import os
import shlex
import sys

KIT_DIRS = ("CLAUDE", ".claude", ".git", ".backups")
GLOB = set("*?[")


def project_root(start: str) -> str | None:
    d = os.path.realpath(start)
    while True:
        if os.path.isfile(os.path.join(d, "CLAUDE", "project.json")):
            return d
        up = os.path.dirname(d)
        if up == d:
            return None
        d = up


def split_commands(cmd: str) -> list[list[str]]:
    lex = shlex.shlex(cmd, posix=True, punctuation_chars=";&|()<>")
    lex.whitespace_split = True
    out, cur = [], []
    for t in lex:
        if t and all(c in ";&|()" for c in t):
            out.append(cur); cur = []
        else:
            cur.append(t)
    out.append(cur)
    return [c for c in out if c]


def targets(c: list[str]) -> list[str]:
    """Paths a simple command would modify (best effort)."""
    paths: list[str] = []
    words: list[str] = []
    i = 0
    while i < len(c):                       # peel redirects off first
        if c[i] in (">", ">>", ">|") and i + 1 < len(c):
            paths.append(c[i + 1]); i += 2; continue
        if c[i] in ("<",) and i + 1 < len(c):
            i += 2; continue
        words.append(c[i]); i += 1
    if words and words[-1].isdigit() and paths:   # 2>file leaves a stray "2"
        words = words[:-1]
    if not words:
        return paths
    prog = os.path.basename(words[0])
    args = [a for a in words[1:] if not a.startswith("-")]
    opts = [a for a in words[1:] if a.startswith("-")]
    if prog in ("rm", "rmdir", "mv", "tee", "truncate", "touch", "shred", "unlink"):
        paths += args
    elif prog in ("cp", "ln", "install", "rsync") and args:
        paths.append(args[-1])
    elif prog == "dd":
        paths += [a[3:] for a in words[1:] if a.startswith("of=")]
    elif prog in ("sed", "gsed", "perl") and any(o.startswith("-i") or o.startswith("-pi")
                                                 or o == "--in-place" for o in opts):
        paths += args[1:]                   # args[0] is the script
    elif prog == "git" and args:
        sub = args[0]
        rest = words[words.index(sub) + 1:]
        if sub in ("rm", "mv", "restore", "clean", "stash"):
            files = [a for a in rest if not a.startswith("-")]
            paths += files if files else ["."]
        elif sub == "checkout" and "--" in rest:
            paths += rest[rest.index("--") + 1:]
    return paths


def is_content(path: str, cwd: str, root: str, dirs: list[str]) -> bool:
    p = os.path.expanduser(path)
    base = p
    while base and GLOB & set(os.path.basename(base)):   # content/*.md -> content
        base = os.path.dirname(base)
    full = os.path.realpath(os.path.join(cwd, base or "."))
    rel = os.path.relpath(full, root)
    if rel == ".." or rel.startswith(".." + os.sep):
        return False
    for d in dirs:
        d = d.strip().rstrip("/")
        if d in ("", "."):
            top = rel.split(os.sep, 1)[0]
            if top in KIT_DIRS:
                continue
            if rel == "." or os.path.isdir(full):   # a directory may hold prose
                return True
            name = os.path.basename(p)
            if name.lower().endswith((".md", ".markdown")) or fnmatch.fnmatch(name.lower(), "*.md"):
                return True
        elif rel == d or rel.startswith(d + os.sep) or (d + os.sep).startswith(rel + os.sep) \
                or rel == ".":
            return True
    return False


def decide(data: dict) -> str | None:
    """Return an 'ask' reason, or None to allow."""
    if data.get("tool_name") != "Bash":
        return None
    cwd = data.get("cwd") or os.getcwd()
    root = project_root(os.environ.get("CLAUDE_PROJECT_DIR") or cwd)
    if not root:
        return None
    try:
        cfg = json.load(open(os.path.join(root, "CLAUDE", "project.json"), encoding="utf-8"))
    except Exception:
        return None
    if cfg.get("type") != "writing":
        return None
    dirs = [str(d) for d in (cfg.get("content") or {}).get("dirs") or []]
    if not dirs:
        return None
    cmd = (data.get("tool_input") or {}).get("command") or ""
    hits: list[str] = []
    for c in split_commands(cmd):
        if c[0] == "cd" and len(c) > 1:
            cwd = os.path.realpath(os.path.join(cwd, os.path.expanduser(c[1])))
            continue
        hits += [t for t in targets(c) if is_content(t, cwd, root, dirs)]
    if not hits:
        return None
    shown = ", ".join(dict.fromkeys(hits))
    return (f"This command would modify the user's content ({shown}). In a writing "
            "project prose is never changed without being asked (CLAUDE/TYPE.md): "
            "approve only if Mike asked for exactly this, and take a backup.sh "
            "snapshot first.")


def main() -> int:
    try:
        reason = decide(json.load(sys.stdin))
    except Exception:   # a guard that errors would block every Bash call
        return 0
    if reason:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                                 "permissionDecision": "ask",
                                                 "permissionDecisionReason": reason}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
