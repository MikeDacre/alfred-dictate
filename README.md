# alfred-dictate
Use hotkeys to dictate with Alfred and your chosen AI engine. ALPHA

Currently unusable.

## Usage
`cmd+ctr+shift+d` = start dictation. A UI will open indicating recording. Recordings are saved to the temp location defined in Alfred

## Workflow
Hotkey starts recording with a small utility, saves file to disk (you need to remove them yourself for now), sends to your model (default Deepgram Nova 3), then sends transcript to claude (see [cleaning-prompt-example.md]) to be cleaned but otherwise not changed, then places the result in the clipboard. An additional hotkey (default `cmd+shift+y`) can type the clipboard contents.

Uses Alfred UI for you to keep track of where in the flow you are.
