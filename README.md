# Document Comparison Tool

Compare two versions of the same Word or PowerPoint document side by side and
see exactly what was removed, what was added and what was rewritten — down to
the individual words inside each paragraph.

Built for the loop every thesis, report or proposal goes through: you hand in a
document, it comes back with feedback, and you need to check what actually
changed between the version you submitted and the revised one.

![Screenshot of the comparison view](docs/screenshot.png)

- **No installation, no dependencies.** Only Python 3.8+ from the standard
  library. `.docx` and `.pptx` are ZIP archives full of XML, so no `python-docx`
  or `python-pptx` is required.
- **Fully offline.** Nothing is uploaded anywhere. The app starts a local server
  on `127.0.0.1` that only your own machine can reach, and the documents live in
  memory for as long as the window is open.
- **Word-level diffing.** Rewritten paragraphs are paired up and the exact words
  that changed are highlighted on both sides.

## Quick start

```bash
git clone https://github.com/VisualVillan/Document-Comparison-Tool.git
cd Document-Comparison-Tool
python app.py
```

Your browser opens automatically. On Windows you can double-click
**`Compare.bat`** instead; on macOS/Linux, `./compare.sh` (run
`chmod +x compare.sh` once).

Then:

1. In the **BEFORE** box pick the version you submitted (`...` button, or drag
   the file onto it).
2. In the **AFTER** box pick the revised version.
3. The comparison runs by itself. Walk through the changes with **F8** / **F7**.

Two sample documents are in [`examples/`](examples) if you want to try it
immediately.

## What the colours mean

| Colour | Meaning |
|---|---|
| Red (left) | Paragraph that was there before and is gone now |
| Green (right) | New paragraph |
| Blue (both sides) | Rewritten paragraph; inside it, what went out is red and what came in is green |
| Yellow | Same text, only formatting or whitespace changed |
| Diagonal hatching | Gap: nothing on that side corresponds |

The bottom bar totals how many paragraphs were removed, added and rewritten,
and how similar the two versions are overall.

## Features

- **Side-by-side aligned view** with a change map on the left edge; click it to
  jump anywhere in the document.
- **Changes only** mode hides identical stretches and keeps two lines of
  context; click a folded bar to expand it.
- **Comparison options** — ignore whitespace, case, accents, punctuation or list
  numbering. Useful when a reviewer only renumbers sections, or when the only
  difference is diacritics. Changing an option re-runs the comparison.
- **Word comments panel** — the balloons reviewers leave in the margin of a
  `.docx`, with author and date, from both versions at once.
- **Track changes aware** — text deleted with track changes is ignored and
  inserted text is taken as final, so you compare the document as it would look
  with every mark accepted.
- **Find** across both documents (Ctrl+F).
- **Export** as a standalone HTML report, or print to PDF.

### Keyboard shortcuts

| Key | Action |
|---|---|
| F8 / Alt+Down | Next block of changes |
| F7 / Alt+Up | Previous block |
| F5 | Compare again |
| Ctrl+F | Find |
| Esc | Close the find bar or the options menu |

## Supported formats

**.docx**, **.pptx**, `.txt`, `.md`, `.csv`, `.tex`.

From Word it reads paragraphs, headings and tables. From PowerPoint it reads
slides in presentation order, with their titles, text and tables (plus speaker
notes if you turn that option on).

The legacy `.doc` and `.ppt` binary formats are not supported — open them in
Office and save as `.docx` / `.pptx`.

Text content is compared, not visual layout: images appear as `[image]`, and
equations, charts and styling are out of scope.

## How it works

```
app.py          local HTTP server (standard library only) + JSON API
extractor.py    unzips the document and turns its XML into a list of paragraphs
diffengine.py   aligns the two lists and marks what changed
web/            the interface (plain HTML, CSS and JavaScript, no framework)
```

The comparison runs in two passes. First `difflib.SequenceMatcher` aligns the
two paragraph lists to find the equal, inserted and deleted stretches. Inside
each replaced stretch, a Needleman–Wunsch alignment pairs paragraphs by
similarity, so a paragraph that was edited is shown as one rewritten row rather
than a deletion plus an unrelated insertion. Paragraph similarity is measured
over words rather than characters, which is roughly 40x cheaper and truer to
how prose is edited; short headings fall back to character comparison. Finally,
each matched pair gets a word-level diff for the inline highlighting.

A ~1500-paragraph thesis with a third of its text rewritten compares in about
two seconds. Ordinary documents take hundredths of a second.

## Contributing

Issues and pull requests are welcome. The project deliberately has no
dependencies — please keep it that way, and keep the code readable over clever.

## License

[MIT](LICENSE) © VisualVillan
