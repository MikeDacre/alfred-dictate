#!/usr/bin/env python3
"""mdtables.py — pad markdown table columns so they line up as plain text.

  mdtables.py FILE...          realign every table in place (only if changed)
  mdtables.py --check FILE...  list files whose tables are not aligned; exit 1
  mdtables.py -                filter stdin to stdout
  mdtables.py --hook           Claude Code PostToolUse adapter: reads the hook
                               JSON on stdin, realigns tool_input.file_path
                               when it is a .md/.markdown file; always exit 0

Touches table rows only, and only their whitespace (plus the outer pipes,
which it always writes): prose, lists, headings and fenced code are passed
through byte for byte. A GFM table is a header row and a delimiter row with
the same number of cells, then every following line that still holds an
unescaped pipe. Cells split on unescaped pipes (GFM splits inside code spans
too). A row with MORE cells than the header is ignored by GFM renderers, so a
table holding one is left untouched rather than guessed at; a short row is
padded with empty cells. Widths are display widths: East Asian wide/full
characters count two, combining marks and zero-width characters none.
python3 standard library only.
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path

FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
DELIM_CELL = re.compile(r"^\s*:?-+:?\s*$")
ZERO_WIDTH = {"​", "‌", "‍", "⁠", "﻿"}
MD_SUFFIXES = {".md", ".markdown"}


def width(s: str) -> int:
    """Display width of s in a monospace terminal."""
    w = 0
    for ch in s:
        if ch in ZERO_WIDTH or unicodedata.combining(ch) \
                or 0xFE00 <= ord(ch) <= 0xFE0F:
            continue
        w += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return w


def split_row(line: str) -> list[str] | None:
    """Cells of a table row, or None when the line holds no unescaped pipe."""
    s = line.strip()
    cells, cur, i, pipes = [], [], 0, 0
    while i < len(s):
        ch = s[i]
        if ch == "\\" and i + 1 < len(s):
            cur.append(s[i:i + 2])
            i += 2
            continue
        if ch == "|":
            pipes += 1
            cells.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
        i += 1
    cells.append("".join(cur))
    if not pipes:
        return None
    if s.startswith("|"):
        cells = cells[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        cells = cells[:-1]
    return [c.strip() for c in cells]


def align_of(cell: str) -> str:
    c = cell.strip()
    left, right = c.startswith(":"), c.endswith(":")
    return "c" if left and right else "r" if right else "l" if left else ""


def pad(text: str, n: int, how: str) -> str:
    gap = n - width(text)
    if how == "r":
        return " " * gap + text
    if how == "c":
        return " " * (gap // 2) + text + " " * (gap - gap // 2)
    return text + " " * gap


def render(rows: list[list[str]], aligns: list[str], indent: str) -> list[str]:
    """Rows (header first, delimiter excluded) back to padded lines."""
    n = len(aligns)
    rows = [r + [""] * (n - len(r)) for r in rows]
    widths = [max([3] + [width(r[i]) for r in rows]) for i in range(n)]
    out = [indent + "| " + " | ".join(pad(c, widths[i], aligns[i])
                                      for i, c in enumerate(rows[0])) + " |"]
    dl = []
    for i, a in enumerate(aligns):
        w = widths[i]
        dl.append(":" + "-" * (w - 2) + ":" if a == "c" else
                  "-" * (w - 1) + ":" if a == "r" else
                  ":" + "-" * (w - 1) if a == "l" else "-" * w)
    out.append(indent + "| " + " | ".join(dl) + " |")
    for r in rows[1:]:
        out.append(indent + "| " + " | ".join(pad(c, widths[i], aligns[i])
                                              for i, c in enumerate(r)) + " |")
    return out


def format_text(text: str) -> str:
    """Return text with every GFM table padded; everything else unchanged."""
    crlf = "\r\n" in text
    lines = text.replace("\r\n", "\n").split("\n")
    out: list[str] = []
    fence: str | None = None
    i = 0
    while i < len(lines):
        line = lines[i]
        m = FENCE.match(line)
        if fence:
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence) \
                    and not line.strip()[len(m.group(1)):].strip():
                fence = None
            out.append(line)
            i += 1
            continue
        if m:
            fence = m.group(1)
            out.append(line)
            i += 1
            continue
        head = split_row(line)
        delim = split_row(lines[i + 1]) if head and i + 1 < len(lines) else None
        if not (head and delim and len(head) == len(delim)
                and all(DELIM_CELL.match(c) for c in delim)):
            out.append(line)
            i += 1
            continue
        j, body = i + 2, []
        while j < len(lines) and lines[j].strip():
            r = split_row(lines[j])
            if r is None:
                break
            body.append(r)
            j += 1
        if any(len(r) > len(head) for r in body):
            out.extend(lines[i:j])
        else:
            indent = line[:len(line) - len(line.lstrip())]
            out.extend(render([head] + body, [align_of(c) for c in delim], indent))
        i = j
    res = "\n".join(out)
    return res.replace("\n", "\r\n") if crlf else res


def format_file(path: Path, check: bool = False) -> bool:
    """Realign path's tables; True when it changed (or, with check, would)."""
    # newline="" on both sides: universal-newline mode would turn CRLF into LF
    with open(path, encoding="utf-8", newline="") as fh:
        old = fh.read()
    new = format_text(old)
    if new == old:
        return False
    if not check:
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(new)
    return True


def hook() -> int:
    """PostToolUse: realign the edited file if it is markdown. Never fails."""
    try:
        data = json.load(sys.stdin)
        ti = data.get("tool_input") or {}
        p = Path(ti.get("file_path") or ti.get("notebook_path") or "")
        if p.suffix.lower() in MD_SUFFIXES and p.is_file():
            format_file(p)
    except Exception:  # a formatting hook must never become a tool error
        pass
    return 0


def main(argv: list[str]) -> int:
    if argv[:1] == ["--hook"]:
        return hook()
    check = bool(argv) and argv[0] == "--check"
    files = argv[1:] if check else argv
    if not files or files == ["-"]:
        sys.stdout.write(format_text(sys.stdin.read()))
        return 0
    rc = 0
    for f in files:
        p = Path(f)
        if format_file(p, check):
            print(f"{'unaligned' if check else 'aligned'}  {f}")
            rc = 1 if check else rc
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
