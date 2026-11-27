# Roadmap — Alfred Dictate

Owner: Mike Dacre. Claude reads this every session and treats it as intent.
Claude may append, reorder within a milestone, and move shipped items to **Done**
with the version that shipped them. Claude does not delete or reword my items —
it proposes.

Status keys: `[ ]` todo · `[~]` in progress (branch noted) · `[x]` done · `[?]` undecided

---

## Now — v0.2.0 — "the loop closes"

The whole pipeline working end to end on my own machine, once, without me
touching a terminal.

- [ ] `alfred-dictate toggle` — start capture on first press, finalise the WAV on
      second press, fire the `audio_to_text` external trigger. State in a file so
      the two presses are separate processes.
- [ ] Recording UI in Alfred's Text View: elapsed time and a **live input level**,
      re-run on a timer. The level is not decoration — a denied mic grant records
      silence without erroring, and this is the only place that is visible.
- [ ] `alfred-dictate transcribe` — WAV to Deepgram `nova-3-medical`, write
      `<stamp>.raw.txt`, fire `transcript_clean`.
- [ ] `alfred-dictate clean` — raw transcript to `claude-sonnet-5-5` with
      `cleaning-prompt.md` as a cached system prefix, write `<stamp>.clean.txt`,
      copy to clipboard, notify.
- [ ] Config resolution: Alfred workflow variables first, `project.yaml` second,
      documented defaults last. Device selected by name.
- [ ] Device picker — list input devices by name so I can set it once and see
      which one Alfred will actually open.

## Next — v0.3.0 — "it gets my words right"

- [ ] Feed the dictionary to Deepgram as `keyterm` instead of asking Sonnet to
      repair misheard proper nouns after the fact. Budget is 500 tokens total, so
      this needs a selection strategy, not a dump.
- [ ] Split `cleaning-prompt.md` into the parts Deepgram should see (terms) and
      the parts only Sonnet should (voice commands, formatting rules).
- [ ] Retention: age out `temp_location` on a schedule instead of "you need to
      remove them yourself for now".
- [ ] Error surfacing — an API failure should land in the Alfred UI with the raw
      transcript preserved, never a lost recording.

## Later / maybe

- [?] Streaming transcription, so partial text appears in the Text View while I
      am still talking. Deepgram supports it on this model; it is a different
      shape of code and should not block the batch path working.
- [?] Pluggable transcription back end (Whisper/MacWhisper locally) for anything
      I would rather not send to a cloud.
- [?] Per-application cleaning profiles — dictating into a chart is not
      dictating into a commit message.
- [?] Publish to the Alfred gallery. Needs the configuration story to be good
      enough that someone who is not me can set it up.

## Non-goals

Things deliberately out of scope, so Claude stops proposing them.
- A GUI of its own. Alfred *is* the UI; that is the entire point.
- Becoming a general transcription app. This exists to put cleaned text at my
  cursor.
- Rewriting what I said. The cleaning step fixes errors; it does not improve
  my prose, and any feature that blurs that line is a non-goal.
- Shipping my dictionary. The example prompt stays a stub forever.

## Open questions

Claude: add questions here rather than guessing; I'll answer them between sessions.
- Should the `type` hotkey type the *cleaned* transcript directly, or keep going
  through the clipboard as it does now? Clipboard is simpler and survives a
  crash, but it clobbers whatever I had copied.
- Is a failed cleaning step allowed to fall back to the raw transcript on the
  clipboard, or should it refuse and tell me?
