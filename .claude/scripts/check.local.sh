#!/usr/bin/env bash
# check.local.sh — Alfred Dictate's own checks. PROJECT-OWNED: the kit
# scaffolds this stub once and never touches it again (adopt.sh --update
# refreshes every other script in .claude/scripts/, but not this one).
#
# .claude/scripts/check.sh runs this last, after its generic checks. A non-zero exit is
# a FAIL, and check.sh gates `session.sh end` and `release.sh` — so what you
# assert here is what this project refuses to ship without.
#
# This is the home for the invariants only this project can state. check.sh
# knows about placeholders, changelogs and symlinks; it cannot know that your
# editor config has to load its own init file, that the site has to build, or
# that a backup profile has to have a restore drill recorded. Say nothing when
# all is well — print only on failure.
#
# Examples:
#   command -v pandoc >/dev/null || { echo "pandoc missing — man page cannot build"; exit 1; }
#   python3 -c 'import tomllib,pathlib; tomllib.loads(pathlib.Path("pyproject.toml").read_text())' \
#     || { echo "pyproject.toml is not valid TOML"; exit 1; }
#   for f in bin/*; do [ -x "$f" ] || { echo "bin/$(basename "$f") is not executable"; exit 1; }; done
#
# session_worktrees=true: a check against something UNTRACKED (an unmanaged
# sub-repo sitting under the project root, say) must resolve it against the
# main checkout, not $PWD — a linked worktree never has untracked content,
# no matter which hook triggers it. `. "$(dirname "$0")/lib.sh"` then
# `$(mainroot)/code/some-subrepo` is the pattern; see lib.sh's mainroot().
#
# Nothing is asserted yet. Add the first check the day this project grows an
# invariant worth protecting, and delete this paragraph.
exit 0
