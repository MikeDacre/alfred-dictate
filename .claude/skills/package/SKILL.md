---
name: package
description: Rebuild and install the Alfred Dictate workflow. Use whenever the Alfred side of the project changes, or when Mike says "package the workflow", "rebuild the workflow", "install the workflow", "update Alfred", "re-import it", or asks why an Alfred change has not taken effect.
---

# Package the Alfred workflow

The wrong way is easy to reach for, which is why this skill exists: there is a
`.alfredworkflow` sitting in `packages/`, and it is **not** the source. It is a
zip — opaque diffs, unmergeable — and it is Mike's original 0.0.1 export kept
only for reference.

## The source of truth

`workflow/info.plist` (XML, so it diffs) plus `workflow/icon.png`.

## To change the workflow

Either edit `workflow/info.plist` directly, or — for anything involving hotkeys,
object wiring or the Text View, where the visual editor is simply better — edit
it in **Alfred 6**, export, and unpack the export back over `workflow/`:

```
unzip -qo <exported>.alfredworkflow -d /tmp/wf && \
  plutil -convert xml1 -o workflow/info.plist /tmp/wf/info.plist
```

Convert to `xml1` every time. A binary plist committed here throws away the
diff and the next merge.

## To build and install

```
bash bin/package-workflow.sh            # -> dist/alfred-dictate.alfredworkflow
bash bin/package-workflow.sh --install  # ...and hand it to Alfred to import
```

The script lints the plist, stamps `VERSION` into it, and zips with `-X` so no
`__MACOSX` junk ends up in the archive.

## Before you say it works

Importing replaces the installed workflow but **does not** re-ask for Mike's
workflow configuration if the variable names are unchanged — and silently
leaves it blank for any variable you renamed. After an import that touched
`userconfigurationconfig`, check that `temp_location`, `cleaning_prompt` and the
model variables are still populated in Alfred's workflow configuration.

Hotkeys are stored per-machine and are **not** carried in the export. A fresh
import has no hotkey bound; that is expected, not a bug.
