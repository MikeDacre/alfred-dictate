#!/usr/bin/env bash
# package-workflow.sh — zip workflow/ into an importable .alfredworkflow.
#
# workflow/info.plist is the source of truth. Alfred reads an XML plist as
# happily as a binary one, so we keep it as XML to stay diffable and
# mergeable; nothing here converts it.
#
#   bash bin/package-workflow.sh            # -> dist/alfred-dictate.alfredworkflow
#   bash bin/package-workflow.sh --install  # ...and open it so Alfred imports it
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"

SRC=workflow
OUT=dist/alfred-dictate.alfredworkflow
INSTALL=0
[ "${1:-}" = "--install" ] && INSTALL=1

[ -f "$SRC/info.plist" ] || { echo "no $SRC/info.plist — nothing to package" >&2; exit 1; }
plutil -lint "$SRC/info.plist" >/dev/null || { echo "$SRC/info.plist is not a valid plist" >&2; exit 1; }

# Keep the plist's version in step with VERSION so an imported workflow reports
# the release it came from.
if [ -f VERSION ]; then
  plutil -replace version -string "$(tr -d '[:space:]' < VERSION)" "$SRC/info.plist"
fi

mkdir -p dist
rm -f "$OUT"
# -X drops resource forks and extended attributes; Alfred chokes on __MACOSX.
( cd "$SRC" && zip -qrX "../$OUT" . -x '.*' )
echo "built $OUT"

if [ "$INSTALL" = 1 ]; then
  open "$OUT"
  echo "handed to Alfred — confirm the import dialog"
fi
