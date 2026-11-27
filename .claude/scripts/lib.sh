#!/usr/bin/env bash
# lib.sh — shared helpers, sourced by the kit scripts before they cd anywhere.
# No side effects, no dependencies beyond git. 3.2-safe.

# SDIR — the directory the kit scripts live in (.claude/scripts in a project,
# scripts/ in the kit). Every script reaches its siblings through it, so
# nothing depends on a `scripts` symlink at the project root — a project may
# own that name itself.
SDIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# proot — print the project root. The nearest ancestor holding CLAUDE/CLAUDE.md
# wins; failing that the git top level; failing that $PWD.
# CLAUDE/ is asked FIRST on purpose. `git rev-parse --show-toplevel` answers
# with an ANCESTOR repository when the project root is not one itself
# (git.vcs = none inside a tree that is a repo), which would silently point
# every script at somebody else's project.
# The walk also STOPS at a repository boundary (a .git file or directory):
# a linked worktree in claude_repo.mode=subrepo has no CLAUDE/ of its own
# (the parent gitignores it), and walking past its root landed every script
# on the MAIN checkout — session.sh end then committed and pushed the wrong
# tree and reported it clean.
proot() {
  local d="$PWD"
  # ${d%/*} rather than dirname: cfg.sh calls this on every key lookup and a
  # fork per ancestor is a real cost in the session digest.
  while [ -n "$d" ]; do
    [ -f "$d/CLAUDE/CLAUDE.md" ] && { printf '%s\n' "$d"; return 0; }
    [ -e "$d/.git" ] && { printf '%s\n' "$d"; return 0; }
    [ "$d" = "/" ] && break
    d="${d%/*}"; [ -z "$d" ] && d=/
  done
  d=$(git rev-parse --show-toplevel 2>/dev/null)
  [ -n "$d" ] && { printf '%s\n' "$d"; return 0; }
  printf '%s\n' "$PWD"
}

# cfg_init / cfg — CLAUDE/project.json read ONCE per script. cfg.sh costs a
# python start-up per key (~0.3 s on a Mac mini); check.sh asked 17 times and
# the digest 20+, which was most of a session start and of every check.sh
# run. Call cfg_init after cd-ing to proot; cfg then answers from memory with
# cfg.sh's exact semantics (dotted keys, lists space-joined, bools lowercase,
# default when the key is absent). Scripts that run before cfg_init, or
# outside a project, fall back to cfg.sh itself.
CFG_FLAT=""
cfg_init() {
  CFG_FLAT=$(python3 - <<'PY' 2>/dev/null
import json
def walk(v, pre):
    if isinstance(v, dict):
        for k, x in v.items(): walk(x, pre + k + ".")
        return
    key = pre[:-1]
    if isinstance(v, list): val = " ".join(map(str, v))
    elif isinstance(v, bool): val = str(v).lower()
    elif v is None: return
    else: val = str(v)
    print(key + "\t" + val.replace("\n", " "))
try: walk(json.load(open("CLAUDE/project.json")), "")
except Exception: pass
PY
)
  CFG_LOADED=1
}
cfg() {  # cfg <dotted.key> [default]
  if [ "${CFG_LOADED:-0}" = 1 ]; then
    local line
    line=$(printf '%s\n' "$CFG_FLAT" | grep -m1 "^$1	")
    if [ -n "$line" ]; then printf '%s\n' "${line#*	}"; else printf '%s\n' "${2:-}"; fi
  else
    bash "$(dirname "${BASH_SOURCE[0]}")/cfg.sh" "$1" "${2:-}" 2>/dev/null || printf '%s\n' "${2:-}"
  fi
}

# have_git — true when the current directory is itself a repository root.
# Call it after cd-ing to proot. Projects with git.vcs = none answer false, and
# every git-shaped step (branches, push, release, changelog back-fill) stands
# down rather than acting on an enclosing repo.
have_git() { [ -e .git ]; }

# git_ancestor — true when the current directory is NOT a repository root but
# lies inside an enclosing repository's work tree: a nested project (its own
# CLAUDE/, no .git) tracked by a parent workspace repo, e.g. ~/code/hosts/<host>.
# have_git stays false there on purpose — feature, release and sync must never
# branch, tag or push the parent's repository from a nested project. Checks
# that only ask "is this tracked, ignored, committed?" accept either; git
# answers those from a subdirectory with cwd-relative paths.
# git.vcs = none is a declaration, not a guess: a synced vault that happens to
# sit inside some repo's tree stays vcs=none and never borrows that repo.
git_ancestor() {
  [ -e .git ] && return 1
  [ "$(cfg git.vcs git)" = none ] && return 1
  [ "$(git rev-parse --is-inside-work-tree 2>/dev/null)" = true ]
}

# gittop — the enclosing repository's root, for messages from a nested project.
gittop() { git rev-parse --show-toplevel 2>/dev/null; }


# kit_describe <kit-dir> — the version to RECORD for files copied from that
# kit checkout. VERSION alone lied: adopt.sh copied dev's working tree, 50
# commits past v2.0.0, and stamped it 2.0.0. On the release tag (clean) it is
# VERSION; otherwise SemVer build metadata says how far past which tag, e.g.
# 2.0.0+51.geb6459a or 2.0.0+51.geb6459a.dirty. Build metadata never changes
# precedence, so kit-check.sh's sort -V still offers the next release.
kit_describe() {
  local v d n h
  v=$(tr -d ' \n' < "$1/VERSION")
  d=$(git -C "$1" describe --tags --long --dirty --match 'v[0-9]*' 2>/dev/null) || { printf '%s\n' "$v"; return 0; }
  case "$d" in *-dirty) h=.dirty; d=${d%-dirty};; *) h=;; esac
  n=${d%-g*}; n=${n##*-}                 # commits since the tag
  [ "$n" = 0 ] && [ -z "$h" ] && { printf '%s\n' "$v"; return 0; }
  printf '%s+%s.%s%s\n' "$v" "$n" "${d##*-}" "$h"
}

# T <secs> <cmd...> — run under a timeout when one exists. GNU coreutils on
# macOS installs it as gtimeout; stock macOS has neither, so fall through.
T() {
  if command -v timeout >/dev/null 2>&1; then timeout "$@"
  elif command -v gtimeout >/dev/null 2>&1; then gtimeout "$@"
  else shift; "$@"; fi
}

# uncommitted <path> — true when a path differs from HEAD in any way, including
# being untracked. `git diff HEAD -- <path>` never reports an untracked file, so
# it calls a brand-new artifact "clean" and stale() then declares it out of
# date; git status does see it.
uncommitted() { [ -n "$(git status --porcelain -- "$1" 2>/dev/null)" ]; }

# stale <source> <artifact> — exit 0 when <artifact> needs regenerating.
# Git-based, not mtime-based: `git pull` writes both files in arbitrary order,
# so `[ src -nt artifact ]` gives false answers on every other machine.
#   source edited but uncommitted  -> stale unless the artifact is dirty too
#   both committed                 -> stale if source's last commit is not an
#                                     ancestor of the artifact's last commit
stale() {
  local src="$1" art="$2" r d
  [ -f "$src" ] || return 1
  [ -f "$art" ] || return 0
  # No repository: mtime is all there is, and without a `git pull` to write
  # the two files in arbitrary order it is honest enough.
  if ! have_git; then
    [ "$src" -nt "$art" ] && return 0
    return 1
  fi
  if uncommitted "$src"; then
    uncommitted "$art" && return 1
    return 0
  fi
  r=$(git log -1 --format=%H -- "$src" 2>/dev/null)
  d=$(git log -1 --format=%H -- "$art" 2>/dev/null)
  { [ -z "$r" ] || [ -z "$d" ]; } && return 1
  git merge-base --is-ancestor "$r" "$d" 2>/dev/null && return 1
  return 0
}

# kit_root — locate the claude_init kit this project was built from, for the
# "resource library" lookups and the periodic release check (project.yaml).
# Git-locked, not path-locked (project-instructions.txt): never a committed
# path, so the order is
#   1. $CLAUDE_INIT_KIT env var
#   2. project.yaml kit.path (this machine's copy — never committed)
#   3. CLAUDE/.kit-path — the older one-line local override
#   4. a short list of conventional locations
# Prints the path and returns 0 when found; prints nothing and returns 1
# otherwise — callers decide whether that is fatal.
kit_root() {
  local c p
  if [ -n "${CLAUDE_INIT_KIT:-}" ] && [ -f "$CLAUDE_INIT_KIT/scripts/bootstrap.sh" ]; then
    printf '%s\n' "$CLAUDE_INIT_KIT"; return 0
  fi
  if [ -f project.yaml ]; then
    p=$(bash "$(dirname "${BASH_SOURCE[0]}")/ycfg.sh" kit.path "" 2>/dev/null)
    [ -n "$p" ] && [ -f "$p/scripts/bootstrap.sh" ] && { printf '%s\n' "$p"; return 0; }
  fi
  if [ -f CLAUDE/.kit-path ]; then
    p=$(tr -d ' \n' < CLAUDE/.kit-path 2>/dev/null)
    [ -n "$p" ] && [ -f "$p/scripts/bootstrap.sh" ] && { printf '%s\n' "$p"; return 0; }
  fi
  for c in "$HOME/code/projects/claude_init" "$HOME/code/my_code/claude_init" "$HOME/.claude_init" "$HOME/code/claude_init"; do
    [ -f "$c/scripts/bootstrap.sh" ] && { printf '%s\n' "$c"; return 0; }
  done
  return 1
}

# generated_pairs — print "source<TAB>artifact" for every project.json
# build.generated entry, plus README -> man page when build.man is set.
generated_pairs() {
  python3 - <<'PY' 2>/dev/null
import json
try:
    c = json.load(open("CLAUDE/project.json"))
except Exception:
    raise SystemExit
b = c.get("build", {})
for g in b.get("generated", []) or []:
    if g.get("source") and g.get("artifact"):
        print(f"{g['source']}\t{g['artifact']}")
if b.get("man"):
    print(f"README.md\t{b['man']}")
PY
}

# in_worktree — true when the current directory is a LINKED worktree, not the
# main checkout. A linked worktree's .git is a file pointing elsewhere, so
# --git-dir and --git-common-dir diverge; in the main checkout they match.
in_worktree() { [ "$(git rev-parse --git-dir 2>/dev/null)" != "$(git rev-parse --git-common-dir 2>/dev/null)" ]; }

# remote_host <url> — print the host a remote URL points at; empty for a
# plain filesystem path (file://, relative, or absolute — nothing to travel
# to, so exposure_ok never gates it). Handles https/ssh/git:// and the
# scp-like git@host:path form; a bare port on an ssh:// URL is stripped.
remote_host() {
  python3 - "$1" <<'PY'
import re, sys
url = sys.argv[1]
m = re.match(r'^[a-zA-Z][a-zA-Z0-9+.-]*://', url)
if m:
    m2 = re.match(r'(?:[^@/]*@)?([^/:]+)(?::\d+)?', url[m.end():])
    print(m2.group(1) if m2 and m2.group(1) else "")
else:
    m2 = re.match(r'^(?:[^@/]*@)?([^/:]+):', url)
    print(m2.group(1) if m2 and '/' not in url.split(':', 1)[0] else "")
PY
}

# exposure_ok <remote-name> — false only when CLAUDE/project.json says
# exposure: isolated AND <remote-name>'s host is not on project.yaml's
# git.allowed_remote_hosts (CLAUDE.md §8: the authorised-host list is the
# user's, so it lives in project.yaml, not project.json). public/private
# projects, a remote that does not exist, and a local filesystem path (no
# host — it never leaves the machine) all pass unconditionally; this is the
# one gate release.sh/sync.sh must check before ANY push, in place of the old
# "does a remote called origin exist" test (TODO 46).
exposure_ok() {
  [ "$(cfg exposure private)" = isolated ] || return 0
  local url host hosts h
  url=$(git remote get-url "$1" 2>/dev/null) || return 0
  host=$(remote_host "$url")
  [ -n "$host" ] || return 0
  hosts=$(bash "$(dirname "${BASH_SOURCE[0]}")/ycfg.sh" git.allowed_remote_hosts "" 2>/dev/null)
  for h in $hosts; do [ "$h" = "$host" ] && return 0; done
  return 1
}

# mainroot — print the MAIN checkout's path, even when $PWD is a linked
# worktree. `git worktree list --porcelain`'s first entry is always the main
# working tree (git's own convention), so this is reliable regardless of how
# deeply the current worktree is nested on disk (a kit feature worktree
# living inside a Claude Code session worktree, say — both are just entries
# in one flat list). Falls back to `proot` when there is no worktree at all
# (a plain single checkout, or git.vcs=none).
#
# What this is FOR: a hook or check that must read something that only
# exists in the main checkout's WORKING TREE — untracked content (an
# unmanaged sub-repo sitting under the project root, a machine-specific
# directory) that a linked worktree can never have, because a worktree only
# ever gets the repository's TRACKED files. No hook-installation trick
# changes that; the check itself has to deliberately target `$(mainroot)`
# instead of `$PWD`. (If the content should exist in every worktree, it
# belongs in git — a real submodule, CLAUDE.md §7 — not this escape hatch.)
mainroot() {
  local m
  m=$(git worktree list --porcelain 2>/dev/null | awk '/^worktree /{print $2; exit}')
  [ -n "$m" ] && printf '%s\n' "$m" || proot
}
