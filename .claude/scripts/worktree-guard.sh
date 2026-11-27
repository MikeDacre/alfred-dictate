#!/usr/bin/env bash
# worktree-guard.sh — Claude Code worktree hooks.
#
#   worktree-guard.sh               PreToolUse (Edit|Write|NotebookEdit): branch routing
#   worktree-guard.sh check [dir]   outstanding work in a worktree; exit 2 if any
#   worktree-guard.sh guard-remove  PreToolUse (Bash|ExitWorktree): refuse removal
#   worktree-guard.sh autosave      SessionEnd: local wip commit in a dirty worktree
#
# Branch routing (the default, no argument):
#
# Mechanical backstop for CLAUDE.md section 0/2: when git.session_worktrees
# is true (type=code), a file write must land on a feat/fix/hotfix/chore/ideas
# branch, never on dev or main directly. Without this, the routing instruction
# in the session digest is only advisory — a short session can read it, skip
# straight to editing anyway, and the first anyone hears of it is a dirty dev
# checkout (claude-init TODO 65, confirmed 2026-09-19: session claude-init-0f
# edited ROADMAP.md directly on dev, uncommitted, no worktree).
#
# Deliberately narrow: it only ever gates the Edit/Write/NotebookEdit TOOLS, so
# it cannot interfere with a kit script's own git-level commits (release.sh,
# session.sh end, feature.sh finish/merge-dev all write files via Bash/python,
# never via this hook's tools) — the one thing that would be expensive to get
# wrong. Fails open on anything it cannot positively determine: a guardrail
# that blocks by mistake is worse than one that misses a case.
#
# stdin: PreToolUse hook JSON ({"tool_name", "tool_input":{"file_path"|
# "notebook_path"}, "cwd", ...}). stdout: nothing (allow) or a
# hookSpecificOutput/permissionDecision=deny JSON (block). Always exits 0 —
# the hook's OWN failure must never itself become a tool-call error.
set -uo pipefail
. "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib.sh"

# ---------------------------------------------------------------------------
# Removal guard (Mike 2026-10-08: one worktree per chat, every change merged
# to dev before the worktree goes). Confirmed in dotfiles: a worktree was
# removed while plan documents still held uncommitted annotations; the commits
# survived only because they had been pushed. A worktree holds OUTSTANDING
# work when its tree is dirty (untracked included), its branch has commits
# not on dev, or commits its upstream lacks. Ported from dotfiles'
# .claude/scripts/worktree-guard.local.sh.
#
#   check [dir]   print the blockers for dir (default .); exit 2 if any
#   guard-remove  PreToolUse (Bash|ExitWorktree): deny `git worktree remove`,
#                 `rm -r` over a worktree, or ExitWorktree action=remove
#                 while that worktree holds outstanding work
#   autosave      SessionEnd: a dirty LINKED worktree on a branch gets one
#                 local `wip(<branch>):` commit — never a push (the hook has
#                 ~1.5 s and also fires on /clear, which it skips)

# outstanding <dir> — report blockers; return 2 when the worktree must stay
outstanding() {
  local d="$1" devb br dirty un up unp rc=0
  devb=$(cd "$d" && bash "$SDIR/cfg.sh" git.dev_branch dev 2>/dev/null) || devb=dev
  br=$(git -C "$d" rev-parse --abbrev-ref HEAD 2>/dev/null) || return 0
  dirty=$(git -C "$d" status --porcelain --untracked-files=all 2>/dev/null)
  if [[ "$br" == HEAD ]]; then
    un=$(git -C "$d" log --oneline --no-decorate HEAD --not --branches --remotes 2>/dev/null)
  elif [[ "$br" != "$devb" ]] && git -C "$d" rev-parse -q --verify "$devb" >/dev/null; then
    un=$(git -C "$d" log --oneline --no-decorate "$devb..HEAD" 2>/dev/null)
  fi
  up=$(git -C "$d" rev-parse --abbrev-ref --symbolic-full-name '@{u}' 2>/dev/null) \
    && unp=$(git -C "$d" log --oneline --no-decorate "$up..HEAD" 2>/dev/null)
  echo "WORKTREE $d  branch=$br dev=$devb"
  if [[ -n "$dirty" ]]; then rc=2
    echo "  OUTSTANDING  uncommitted or untracked files ($(printf '%s\n' "$dirty" | wc -l | tr -d ' ')):"
    printf '%s\n' "$dirty" | head -20 | sed 's/^/      /'; fi
  if [[ -n "${un:-}" ]]; then rc=2
    echo "  OUTSTANDING  commits not on $devb ($(printf '%s\n' "$un" | wc -l | tr -d ' ')):"
    printf '%s\n' "$un" | head -20 | sed 's/^/      /'; fi
  if [[ -n "${unp:-}" ]]; then rc=2
    echo "  OUTSTANDING  commits not pushed to $up ($(printf '%s\n' "$unp" | wc -l | tr -d ' ')):"
    printf '%s\n' "$unp" | head -20 | sed 's/^/      /'; fi
  [[ $rc -eq 0 ]] && echo "  CLEAR        nothing outstanding"
  return $rc
}

# is_linked <dir> — a linked worktree has its own gitdir; the main checkout's
# gitdir IS the common dir
is_linked() {
  local gd cd_
  gd=$(git -C "$1" rev-parse --path-format=absolute --absolute-git-dir 2>/dev/null) || return 1
  cd_=$(git -C "$1" rev-parse --path-format=absolute --git-common-dir 2>/dev/null) || return 1
  [[ "$gd" != "$cd_" ]]
}

deny() {  # deny <reason> — PreToolUse JSON on stdout
  python3 -c 'import json,sys; print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": sys.argv[1]}}))' "$1"
}

guard_remove() {
  local input targets t rep="" blocked=0
  input=$(cat)
  case "$input" in
    *ExitWorktree*|*worktree*remove*|*'"rm '*|*' rm '*|*'&&rm '*|*';rm '*) ;;
    *) return 0;;   # fast path: nearly every Bash call
  esac
  # python decides WHICH worktrees the call would remove; bash judges each
  targets=$(printf '%s' "$input" | python3 -c '
import json, os, shlex, subprocess, sys
try:
    d = json.load(sys.stdin)
except Exception:
    sys.exit(0)
cwd = d.get("cwd") or os.getcwd()
ti = d.get("tool_input") or {}
if d.get("tool_name") == "ExitWorktree":
    if ti.get("action") == "remove":
        print(cwd)
    sys.exit(0)
cmd = ti.get("command") or ""
try:
    lex = shlex.shlex(cmd, posix=True, punctuation_chars=";&|()")
    lex.whitespace_split = True
    toks = list(lex)
except ValueError:
    sys.exit(0)
def worktrees(base):
    try:
        out = subprocess.run(["git", "-C", base, "worktree", "list", "--porcelain"],
                             capture_output=True, text=True, timeout=5).stdout
    except Exception:
        return []
    return [os.path.realpath(l[9:]) for l in out.splitlines() if l.startswith("worktree ")]
def absol(base, p):
    return os.path.realpath(os.path.join(base, os.path.expanduser(p)))
cmds, cur = [], []
for t in toks:
    if t and all(c in ";&|()" for c in t):
        cmds.append(cur); cur = []
    else:
        cur.append(t)
cmds.append(cur)
for c in cmds:
    if not c:
        continue
    if c[0] == "cd" and len(c) > 1:      # `cd x && git worktree remove y`
        cwd = absol(cwd, c[1])
    elif c[0] == "git":
        base, i = cwd, 1
        while i < len(c) and c[i].startswith("-"):
            if c[i] == "-C" and i + 1 < len(c):
                base = absol(base, c[i + 1]); i += 2
            elif c[i] in ("-c", "--git-dir", "--work-tree") and i + 1 < len(c):
                i += 2
            else:
                i += 1
        if c[i:i + 2] == ["worktree", "remove"]:
            args = [a for a in c[i + 2:] if not a.startswith("-")]
            if args:
                print(absol(base, args[0]))
    elif os.path.basename(c[0]) == "rm":
        flags = "".join(a.lstrip("-") for a in c[1:] if a.startswith("-") and not a.startswith("--"))
        if "r" not in flags.lower() and "--recursive" not in c:
            continue
        wts = worktrees(cwd)[1:]       # the first entry is the main checkout
        for a in c[1:]:
            if a.startswith("-"):
                continue
            p = absol(cwd, a)
            for w in wts:
                if w == p or w.startswith(p.rstrip("/") + "/"):
                    print(w)
' 2>/dev/null) || return 0
  [[ -n "$targets" ]] || return 0
  while IFS= read -r t; do
    [[ -d "$t" ]] && is_linked "$t" || continue
    if ! r=$(outstanding "$t"); then blocked=1; rep="$rep$r"$'\n'; fi
  done <<< "$targets"
  [[ $blocked -eq 1 ]] || return 0
  deny "REFUSED: a worktree this would remove still holds outstanding work.
$rep
Finish it first (one worktree per chat, merged to dev before removal): commit
the files, merge the branch into dev (feature.sh finish, from the main
checkout), push. If the work is meant to be thrown away, that is Mike's call:
ask him, and he removes it from his own shell."
}

autosave() {
  local input reason cwd br devb rel sel p gl
  input=$(cat)
  reason=$(printf '%s' "$input" | python3 -c 'import json,sys
try: d = json.load(sys.stdin)
except Exception: d = {}
print(d.get("reason", "")); print(d.get("cwd", ""))' 2>/dev/null)
  cwd=$(printf '%s\n' "$reason" | sed -n 2p); reason=$(printf '%s\n' "$reason" | sed -n 1p)
  [[ "$reason" == clear ]] && return 0      # the session carries on in place
  cd "${cwd:-.}" 2>/dev/null || return 0
  is_linked . || return 0                   # only a linked worktree can vanish
  br=$(git rev-parse --abbrev-ref HEAD 2>/dev/null) || return 0
  devb=$(bash "$SDIR/cfg.sh" git.dev_branch dev 2>/dev/null)
  rel=$(bash "$SDIR/cfg.sh" git.release_branch main 2>/dev/null)
  case "$br" in HEAD|"$devb"|"$rel") return 0;; esac
  [[ -n "$(git status --porcelain --untracked-files=all 2>/dev/null)" ]] || return 0
  cd "$(git rev-parse --show-toplevel)" 2>/dev/null || return 0
  # stage like session.sh end: paths.owned when set, never a nested checkout
  sel=""; for p in $(bash "$SDIR/cfg.sh" paths.owned "" 2>/dev/null); do [[ -e "$p" ]] && sel="$sel $p"; done
  # shellcheck disable=SC2086
  if [[ -n "$sel" ]]; then git add -A -- $sel; else git add -A; fi 2>/dev/null
  gl=$(git diff --cached --diff-filter=A --raw 2>/dev/null | awk '$2=="160000"{print $NF}')
  [[ -n "$gl" ]] && printf '%s\n' "$gl" | while IFS= read -r p; do
    grep -q "path = $p\$" .gitmodules 2>/dev/null || git reset -q -- "$p"; done
  git diff --cached --quiet && return 0
  git commit -q -m "wip($br): autosave uncommitted work at session end

Written by the SessionEnd hook (worktree-guard.sh autosave) so nothing
depends on this worktree directory surviving. Not a reviewed unit of work:
amend, split or reword it before merging to $devb." 2>/dev/null
  return 0
}

case "${1:-}" in
  check)        outstanding "$(cd "${2:-.}" 2>/dev/null && pwd -P || echo "${2:-.}")"; exit $? ;;
  guard-remove) guard_remove; exit 0 ;;
  autosave)     autosave; exit 0 ;;
  "")           ;;   # branch routing, below
  *) echo "usage: worktree-guard.sh [check [dir]|guard-remove|autosave]" >&2; exit 1 ;;
esac

input=$(cat)

# Dependency-free extraction of a single top-level string field. Good enough
# for a plain path/cwd value; anything that fails to extract falls through to
# "allow" below rather than risking a false block on a parse edge case.
extract() {
  printf '%s' "$input" \
    | grep -o "\"$1\"[[:space:]]*:[[:space:]]*\"[^\"]*\"" | head -1 \
    | sed -E 's/.*:[[:space:]]*"([^"]*)"/\1/'
}
file_path=$(extract file_path)
[[ -z "$file_path" ]] && file_path=$(extract notebook_path)
hook_cwd=$(extract cwd)

[[ -z "$file_path" ]] && exit 0

if [[ "$file_path" = /* ]]; then
  target_dir=$(dirname "$file_path")
else
  target_dir="${hook_cwd:-.}/$(dirname "$file_path")"
fi
[[ -d "$target_dir" ]] || target_dir=$(dirname "$target_dir" 2>/dev/null)
[[ -d "$target_dir" ]] || exit 0

cd "$target_dir" 2>/dev/null || exit 0
have_git || exit 0   # not inside a git-tracked location at all

PROOT=$(proot)
cd "$PROOT" 2>/dev/null || exit 0
have_git || exit 0   # proot() can fall back past a repo boundary; re-check

# Fast path: most projects never opt in, and this runs on every Edit/Write —
# skip the python cfg parse (lib.sh's cfg_init) entirely in the common case.
[[ -f CLAUDE/project.json ]] || exit 0
grep -q '"session_worktrees"[[:space:]]*:[[:space:]]*true' CLAUDE/project.json 2>/dev/null || exit 0

cfg_init
[[ "$(cfg type code)" == code ]] || exit 0

PFX=$(cfg git.feature_prefix "feat/")
FIXP=$(cfg git.fix_prefix "fix/")
HOTP=$(cfg git.hotfix_prefix "hotfix/")
BR=$(git rev-parse --abbrev-ref HEAD 2>/dev/null) || exit 0

case "$BR" in
  "$PFX"*|"$FIXP"*|chore/*|"$HOTP"*|ideas) exit 0 ;;
esac

reason="Writing to $file_path would land on branch '$BR', not a feature/fix/hotfix/chore/ideas branch (CLAUDE.md section 0/2). Run: bash .claude/scripts/feature.sh new <slug> (or feature.sh ideas), then edit inside the worktree path it prints — not here."
python3 - "$reason" <<'PY'
import json, sys
print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": sys.argv[1]}}))
PY
exit 0
