#!/usr/bin/env bash
# check.local.sh — Alfred Dictate's own invariants. PROJECT-OWNED: the kit
# scaffolds this stub once and never refreshes it.
#
# check.sh runs this last and gates `session.sh end` and `release.sh`.
# Silence means pass; print only on failure.
set -uo pipefail
fail=0
err() { echo "FAIL  $*"; fail=1; }

# 1. The repo is public and cleaning-prompt.md holds Mike's real dictionary:
#    names, addresses, patient-adjacent terms. It must never become tracked.
if git ls-files --error-unmatch cleaning-prompt.md >/dev/null 2>&1; then
  err "cleaning-prompt.md is TRACKED — it holds personal data and this repo is public."
fi

# 2. The example prompt is tracked on purpose, but must stay stub-valued. A real
#    name list pasted into it is the same leak by another path.
if [ -f cleaning-prompt-example.md ]; then
  if grep -qiE '^\s*-\s+(op://|[0-9]{1,5} [A-Z][a-z]+ (St|Ave|Road|Rd|Street))' cleaning-prompt-example.md; then
    err "cleaning-prompt-example.md looks like it has real entries — keep it stubbed."
  fi
fi

# 3. The Alfred workflow source must be a valid, diffable XML plist. A binary
#    one still imports, so nothing else would catch it.
if [ -f workflow/info.plist ]; then
  plutil -lint workflow/info.plist >/dev/null 2>&1 \
    || err "workflow/info.plist is not a valid plist."
  if ! head -c 64 workflow/info.plist | grep -q '<?xml'; then
    err "workflow/info.plist is binary — convert it: plutil -convert xml1 workflow/info.plist"
  fi
fi

# 4. No transcript or audio may be tracked, whatever the temp location is set to.
leaked="$(git ls-files | grep -iE '\.(wav|m4a|aiff|mp3|flac)$|\.(raw|clean)\.txt$' || true)"
[ -n "$leaked" ] && err "audio/transcript files are tracked: $leaked"

# 5. Project-owned scripts must be executable or they fail only at use time.
for f in bin/*.sh; do
  [ -e "$f" ] || continue
  [ -x "$f" ] || err "$f is not executable."
done

exit $fail
