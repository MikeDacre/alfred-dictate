# alfred-dictate

Hotkey dictation for [Alfred](https://www.alfredapp.com) on macOS. Press a key,
talk, press it again: the recording goes to a speech-to-text model, the raw
transcript goes to Claude to be *corrected but not rewritten*, and the cleaned
text lands on your clipboard.

**ALPHA — not yet usable.** The Alfred workflow skeleton exists; the code behind
it is being built. See [ROADMAP.md](ROADMAP.md).

Defaults are Deepgram **nova-3-medical** for transcription and Claude
**Sonnet 4.5+** for cleaning, both overridable.

## Why

Dictation engines mishear proper nouns and punctuation; general-purpose "clean
this up" prompts rewrite your sentences. This splits the two jobs: a transcription
model that knows the vocabulary, then a cleaning pass bound by explicit rules that
is forbidden to add, remove or rephrase anything.

## Requirements

- macOS with **Alfred 6** and the Powerpack
- Python 3.11+ and [uv](https://docs.astral.sh/uv/)
- A [Deepgram](https://console.deepgram.com) API key
- An [Anthropic](https://platform.claude.com) API key

## Install

```sh
git clone https://github.com/MikeDacre/alfred-dictate
cd alfred-dictate
make -f .claude/Makefile init          # venv + pinned deps
cp cleaning-prompt-example.md cleaning-prompt.md   # then edit it — see below
bash bin/package-workflow.sh --install # builds and hands the workflow to Alfred
```

Then, in Alfred's workflow configuration:

| Variable          | What it is                                        |
| ----------------- | ------------------------------------------------- |
| `temp_location`   | where recordings and transcripts are written      |
| `cleaning_prompt` | path to your `cleaning-prompt.md`                 |
| `dictate_model_1` | transcription model (default `nova-3-medical`)    |

Hotkeys are stored per-machine and are not carried in the export, so bind them
yourself in Alfred after importing. Suggested: `cmd+ctrl+shift+d` to dictate,
`cmd+shift+y` to type the clipboard.

API keys go in `project.yaml`, which is gitignored:

```sh
bash .claude/scripts/secrets-init.sh   # creates it from project.yaml.example
```

A value may be literal, or `1pw op://Vault/Item/credential` to be resolved from
1Password at read time.

## Usage

Press the dictate hotkey. Alfred shows a recording view with elapsed time and a
live input level — **watch the level**: macOS grants microphone access per
application, and a denied grant records silence without reporting an error.

Press the hotkey again to stop. The pipeline runs, Alfred shows you where it is,
and the cleaned transcript goes to your clipboard. Press the type hotkey to have
it typed into whatever has focus, for the apps that refuse a paste.

## The cleaning prompt

`cleaning-prompt-example.md` is a starting point, not a working prompt — copy it
to `cleaning-prompt.md` and make it yours. It defines your dictionary (names,
places, abbreviations), your voice commands (`new paragraph`, `open code block`),
and the hard constraints that stop the model editorialising.

`cleaning-prompt.md` is **gitignored on purpose.** Yours will contain real names
and addresses. Keep it out of the repo, and keep the example stubbed.

## Files on disk

Each dictation writes three files to `temp_location`: the audio, the raw
transcript, and the cleaned transcript. Nothing deletes them yet — that is on the
roadmap, and until then they are yours to clear out. Treat them as sensitive.

## Development

```sh
make -f .claude/Makefile test
make -f .claude/Makefile lint
bash .claude/scripts/check.sh
```

The Alfred workflow's source of truth is `workflow/info.plist`, kept as XML so it
diffs. `packages/Dictate-0.0.1.alfredworkflow` is the original hand-built export,
kept for reference only. Never edit a `.alfredworkflow` zip directly.

## Licence

Apache-2.0. See [LICENSE](LICENSE).
