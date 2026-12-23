# NRVL_NotesMaker

Turns teaching files into polished notes: LaTeX, interactive HTML, or both. Each run makes a teacher edition and a student edition.

## Start the app

Double-click `NRVL_NotesMaker.app`. It opens in your browser. Use **Quit** in the page to stop it.

The same from Terminal:

```bash
./run.sh
```

Keep the app inside this folder. To open it from the Desktop or Dock, make an alias. The first time, macOS may ask to allow access to the folder. Choose **Allow**.

## Setup

| Need | For | Check or install |
|---|---|---|
| Python 3.10 or newer | The app | [python.org](https://www.python.org/downloads/) |
| Pandoc | Word, HTML, Markdown, notebooks, RTF and all equations | `brew install pandoc` |
| `claude` or `codex`, signed in | Writing the notes | Run it once in Terminal and sign in |
| `pdflatex` (optional) | PDF preview and compile check | Without it, use Overleaf |

The first start creates `.venv` in this folder and installs the packages in `requirements.txt`. The app never asks for or stores API keys. It also finds the `codex` command inside ChatGPT.app.

## Use

1. **Upload:** drop files or choose them. Several files make one set of notes. Unreadable files show the reason.
2. **Options:** choose Both, LaTeX or HTML, and Claude or Codex.
3. **Generate:** progress shows the current part. Cancel stops the AI command at once.
4. **Preview:** switch between HTML, LaTeX and PDF, and between the teacher and student editions.
5. **Export:** copy or download. Everything is also saved in `output/`.

**What is sent to the AI:** the text of your files. Speaker notes and image files are not sent.

- Claude uses your Claude sign-in directly with the Sonnet model. Gateway and model settings in `~/.claude/settings.json` are ignored, because a gateway model can return placeholder text. Usage counts towards your Claude plan.
- Codex runs without your personal Codex settings, so it uses your ChatGPT sign-in directly.

| Edition | Speaker notes | Quiz answers | Source references |
|---|---|---|---|
| Teacher | Shown word for word | Shown | Yes |
| Student | Left out | Blank space | Yes |

**In the notes:** each topic gets plain-words, analogy, definition, common-trap and takeaway boxes where they help, worked solutions with every step, flow and bar diagrams, quizzes, and a table of key terms and symbols.

**Question papers:** the teacher edition teaches the concept and solves every question. The student edition keeps the questions and leaves space for answers. The solutions are written by the AI, not an official answer key.

Anything the AI contributed is labelled **Added**. Unreadable source content is marked **[unclear]**. `coverage.txt` lists slides, pages or sections that the notes do not use, or use only partly. When an answer leaves out more than half of the words of any part, the app asks the AI once more.

## Overleaf

With images:

1. Download **Overleaf .zip**.
2. On Overleaf, choose **New Project**, then **Upload Project**, and pick the zip.
3. Check that the compiler is pdfLaTeX, then select **Recompile**.

Without images, you can paste the copied LaTeX into a blank project. Missing images show as a labelled box, so the file still compiles.

## Install the skill

```bash
./skill/install.sh both
```

Use `claude` or `codex` in place of `both` to install one. It asks before replacing an existing skill and keeps a backup.

| Tool | Folder | Official page |
|---|---|---|
| Claude Code | `~/.claude/skills/nrvl-notesmaker` | [code.claude.com](https://code.claude.com/docs/en/skills) |
| Codex | `~/.agents/skills/nrvl-notesmaker` | [learn.chatgpt.com](https://learn.chatgpt.com/docs/build-skills) |

Then ask: "Use nrvl-notesmaker on ~/Desktop/week3.pptx, output both". The skill stores the path of this folder, so run the installer again if you move it.

You can also run the command yourself:

```bash
./run.sh samples/kmeans.pptx --output both --provider claude --out ~/Desktop
```

## Known limits

- **PPT (old PowerPoint):** needs LibreOffice. Without it, save the file as PPTX first.
- **DOC (old Word):** converted with macOS `textutil`. Images, equations and headings may be lost.
- **PDF:** equations often come out scrambled, so some may be marked [unclear]. Multi-column pages can mix lines. Drawings that are not images are not extracted.
- **Scanned PDFs:** need text recognition (OCR) first.
- **PPTX:** SmartArt, scatter-chart data and WMF, EMF or SVG pictures are marked [unclear].
- **Images:** the AI does not see them. It places them by position and description.
- **CSV:** only the first 200 rows are used.
- **LaTeX:** Chinese, Japanese, Arabic, Indian scripts and emoji cannot be printed with pdfLaTeX here. The LaTeX shows a character code. The HTML is not affected.
- **AI mistakes:** the source references and "Added" labels are written by the AI. Check important facts before class.
- **Codex:** it runs read-only, but it can still read files on this Mac. Use Claude for files you do not trust; it runs with no tools.
- **Time:** in testing, one AI call took 15 to 50 seconds on most runs, and nearly 5 minutes once. A long file needs several calls. A call stops after 15 minutes.
- **Sandboxed sessions:** the skill starts another AI command, so Claude Code or Codex may ask to run it outside the sandbox.

## Tests

```bash
.venv/bin/python -m pip install pytest && .venv/bin/python -m pytest tests
```

The tests use a stand-in for the AI, so they cost nothing. `samples/make_samples.py` rebuilds the made-up sample files.

## About

An NRVL Apps Product. Created by NRVL in NRVL Labs.

Open source under the [MIT License](LICENSE).
