<p align="center"><img src="assets/icon.svg" width="128" alt="NRVL_NotesMaker icon"></p>
<h1 align="center">NRVL_NotesMaker</h1>
<p align="center"><b>Turns teaching files into polished notes: LaTeX, interactive HTML, or both.</b></p>
<p align="center">Each run makes a teacher edition and a student edition.<br>Works with Claude, Codex, GitHub Copilot, Microsoft Copilot, a local model or a free web API.</p>
<p align="center">
<a href="https://github.com/princenrvl/NRVL_NotesMaker/releases/latest"><img src="https://img.shields.io/github/v/release/princenrvl/NRVL_NotesMaker?label=download&color=0f766e" alt="Download the latest release"></a>
<img src="https://img.shields.io/badge/macOS-15%2B-111111" alt="macOS 15 or newer">
<img src="https://img.shields.io/badge/Windows-10%20%7C%2011-111111" alt="Windows 10 or 11">
<img src="https://img.shields.io/badge/chips-Apple%20Silicon%20%7C%20x64-111111" alt="Apple Silicon and x64">
<a href="https://github.com/princenrvl/NRVL_NotesMaker/actions/workflows/windows.yml"><img src="https://img.shields.io/github/actions/workflow/status/princenrvl/NRVL_NotesMaker/windows.yml?label=Windows%20build&labelColor=111111" alt="Windows build status"></a>
<a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-0f766e" alt="MIT License"></a>
<img src="https://img.shields.io/badge/LaTeX-Overleaf%20ready-111111" alt="LaTeX files work on Overleaf">
<img src="https://img.shields.io/badge/notes-work%20offline-111111" alt="Notes work offline">
</p>
<p align="center"><img src="docs/screenshot.png" alt="The app: files and options on the left, a preview of the notes on the right"></p>

## Install the Mac app

For Macs with Apple Silicon (M1 or newer) and macOS 15 or newer.

1. Open `NRVL_NotesMaker.dmg`.
2. Drag NRVL_NotesMaker to Applications, then open it from there.
3. The app does not have an Apple Developer ID yet, so macOS blocks a downloaded copy the first time. Go to **System Settings > Privacy & Security** and select **Open Anyway**.
4. [Choose an AI provider](#choose-an-ai-provider).

Python and Pandoc are inside the app. For the PDF preview you also need `pdflatex`, for example from [MacTeX](https://tug.org/mactex/). Without it, use Overleaf. Notes are saved in `Documents/NRVL_NotesMaker`.

**Build the DMG yourself:** run `mac/build.sh`. It needs Xcode or its command line tools, and the setup below. The file is written to `dist/`. The app needs at least the macOS version that the Pandoc inside it needs: Pandoc from Homebrew works only on your macOS version or newer, so use the [official arm64 Pandoc](https://github.com/jgm/pandoc/releases) for a DMG that you share: `PANDOC=/path/to/pandoc mac/build.sh`.

## Install the Windows app

For 64-bit Windows 10 or 11.

1. Open `NRVL_NotesMaker-Setup.exe`. It installs for your user only and needs no administrator password.
2. The installer is not signed yet, so Windows may show "Windows protected your PC". Select **More info**, then **Run anyway**.
3. Open NRVL_NotesMaker from the Start menu.
4. [Choose an AI provider](#choose-an-ai-provider).

Python and Pandoc are inside the app. Its window uses Microsoft Edge, which is part of Windows; without Edge it opens in your browser. For the PDF preview you also need `pdflatex`, for example from [MiKTeX](https://miktex.org/download). Without it, use Overleaf. Notes are saved in `Documents\NRVL_NotesMaker`. After you close the window, the app stops by itself within about 3 minutes, or at once if you use **Quit**.

**Build the installer yourself:** run `win/build.ps1` on Windows. `.github/workflows/windows.yml` shows every step.

## Run from source

On macOS:

```bash
./run.sh
```

This opens the same app in your browser. Use **Quit** in the page to stop it. The skill uses this version too.

### Setup for running from source

| Need | For | Check or install |
|---|---|---|
| Python 3.10 or newer | The app | [python.org](https://www.python.org/downloads/) |
| Pandoc | Word, HTML, Markdown, notebooks, RTF and all equations | `brew install pandoc` |
| One AI provider | Writing the notes | See [Choose an AI provider](#choose-an-ai-provider) |
| `pdflatex` (optional) | PDF preview and compile check | Without it, use Overleaf |

The first start creates `.venv` in this folder and installs the packages in `requirements.txt`. The app also finds the `codex` command inside ChatGPT.app.

## Choose an AI provider

You need only one of these.

| Choice in the app | Cost | Your file text goes to | What you need |
|---|---|---|---|
| Claude | Your Claude plan | Anthropic | The `claude` command, signed in |
| Codex | Your ChatGPT plan | OpenAI | The `codex` command, signed in |
| GitHub Copilot | Your Copilot plan | GitHub | The `copilot` command, signed in |
| Copilot copy and paste | Free with limits | Microsoft | A Microsoft Copilot account; you copy and paste |
| Local model | Free | Nowhere, it stays on your computer | Ollama, LM Studio or `llama-server` |
| Free web API | Free within the service's limits | The service you choose | An API key from Google Gemini, Groq or OpenRouter |

**Signing in to Claude or Codex**

When the sign-in is missing or has run out, the app shows **Sign in to Claude** or **Sign in to ChatGPT**. Select it and finish in your browser. The app then continues by itself. It never sees your password.

**GitHub Copilot**

GitHub Copilot has a command that NRVL_NotesMaker can start by itself. It works on Windows and macOS.

1. You need a GitHub account with Copilot.
2. Install the command: `winget install GitHub.Copilot` on Windows, or `brew install copilot-cli` on a Mac.
3. Run `copilot` once in a terminal and sign in. Then open NRVL_NotesMaker again.

The app starts it with no tools, so it cannot read your files or run commands. Copilot keeps its own record of each session in the `.copilot` folder of your user.

**Copilot copy and paste**

The Copilot app that is part of Windows does not let other programs use it, so you carry the text yourself:

1. Choose **Copilot copy and paste** and select **Generate notes**.
2. Select **Open Copilot** and start a new chat. On a Mac, or without the app, the Copilot website opens.
3. Copy each message into Copilot and send it, in order.
4. Use the copy button of Copilot's code block, paste the answer into NRVL_NotesMaker and select **Use this answer**.

If the answer stops early, the app gives you a message that asks for the rest. A long file needs one round for about every 3,500 characters. The app shows "Round 2 of 4" and so on, each round has new messages, and the notes appear after the last round. If you cancel, finished rounds are kept until you quit the app. Copilot's limits change, so a message can be too long for your account.

**Local model with Ollama**

1. Install it from [ollama.com](https://ollama.com).
2. Download a model once, for example `ollama pull qwen3:8b` (5.2 GB). With 16 GB of memory, choose a model file of up to about 8 GB.
3. In the app, choose **Local model**. If nothing is listed, select **Find models**.

**Local model with LM Studio (or its Bionic app)**

1. Download a model in LM Studio.
2. In the app, choose **Local model**. If no other model server answers, the app starts LM Studio's server on port 1234, for this computer only.
3. If a run says that the model ran out of space, set the model's context length to 24576 in LM Studio.

For `llama-server`, start it on port 8080 with a context length of 24576 or more. The app sets the context length itself for Ollama. For another port, choose **Free web API**, then **Other address**.

**Free web API**

1. Get a key from [Google AI Studio](https://aistudio.google.com), [Groq](https://console.groq.com) or [OpenRouter](https://openrouter.ai).
2. In the app, choose **Free web API** and the service, paste the key and select **Find models**.
3. Choose a model and generate.

- **Your key:** the app never saves it. You paste it again after you reload the page.
- **Privacy:** free services may use or review your text. [Google says it does](https://ai.google.dev/gemini-api/terms) for free Gemini use. Do not send private or student data.
- **Cost:** for OpenRouter, the app lists only free models. With other services, a key with billing switched on can cost money.

## Use

1. **Upload:** drop files or choose them. Several files make one set of notes. Unreadable files show the reason.
2. **Options:** choose **Notes** or **Solve a paper**. See [Solve a question paper](#solve-a-question-paper). Then choose Both, LaTeX or HTML, and the AI provider. Open **Your branding** to add your college, course, name and logo. They are saved on this computer and are not sent to the AI.
   - **Model:** choose it in the list under the AI provider. Claude offers Sonnet (recommended), Opus, Haiku and Fable, always in the newest version. Codex and GitHub Copilot list the models that their command names. Your plan may not include all of them: if one is refused, the app says so, and you can choose another. For Microsoft Copilot, choose the model in Copilot itself.
   - **Add free images from the web** adds pictures from [Wikimedia Commons](https://commons.wikimedia.org). See [Free images](#free-images).
3. **Generate:** progress shows how many parts are finished. Cancel stops the AI at once.
   - **Time taken** counts from Generate to the end, and separates the AI from making the files. It keeps your last five runs until you close the app, so you can compare models.
   - A long file is sent in parts: up to three at the same time with Claude, Codex or Copilot, two with a web API, one with a local model.
   - If a run fails, or you add another file, generate again: finished parts are reused until you quit the app. If nothing changed since a finished run, you get a new version.
4. **Preview:** switch between HTML, LaTeX and PDF, and between the teacher and student editions.
   - **My notes**, at the top of the window, lists the notes on this computer. Open them again to preview, edit or export them.
5. **Edit** (optional): open the **Edit** tab.
   - Fix text, tables and formulas, or delete blocks and whole sections.
   - Choose who sees a block. **Solution: hidden from students** keeps it out of every student file.
   - Select **Write this section again** to have the AI replace one section. You can say what should change. This is one more AI call.
   - **Save changes** updates every format, both editions and the study aids. **Undo last save** goes back one step.
   - To edit these notes later, open them again with **My notes**.
6. **Question paper** (optional): open the **Question paper** tab after you make notes.
   - Choose topics, total marks, number of questions, difficulty and time. Then select **Make question paper**.
   - You get a paper for students and a marking scheme for you, as LaTeX, PDF and HTML, in the same formats as your notes.
   - The app checks that the marks add up, that each multiple-choice answer is one of the options, and that plain-number formulas in the marking scheme are right. It tells you what it could not fix.
   - The AI can still write a wrong or unclear question. Check every question before you use the paper.
7. **Notebook** (optional): open the **Notebook** tab to make Python practice tasks.
   - The student notebook has starter code and checks. The teacher notebook has the solutions.
   - The app never runs this code. Open the teacher notebook in Jupyter, VS Code or Google Colab and choose **Run All** before you share the student one.
8. **Export:** copy or download. Everything is also saved in `Documents/NRVL_NotesMaker`, or in `output/` when you run from source.

**What is sent to the AI:** the text of your files. Speaker notes are not sent. Pictures are sent only when you choose **Let the AI read them** for [tables in pictures](#tables-in-pictures).

- Claude uses your Claude sign-in directly with the model you choose. Gateway and model settings in `~/.claude/settings.json` are ignored, because a gateway model can return placeholder text. Usage counts towards your Claude plan.
- Codex runs without your personal Codex settings, so it uses your ChatGPT sign-in directly.

| Edition | Speaker notes | Quiz answers | Source references |
|---|---|---|---|
| Teacher | Shown word for word | Shown | Yes |
| Student | Left out | Blank space | Yes |

**Study aids for students**, made from the finished notes with no extra AI call:

| File | What it is |
|---|---|
| `flashcards-student.html` | Cards that turn over, with Next, I know it and Shuffle |
| `practice-student.html` | A quiz that keeps score and names the topics to read again |
| `revision-sheet-student` | One A4 page with formulas, key points, meanings, slip alerts and terms |
| `flashcards-student.txt` | The same cards as an import file for [Anki](https://apps.ankiweb.net). In Anki, choose **File > Import** |

The quiz, the flashcards and the Anki file include the answers to the quiz questions that the app wrote. They never use questions or solutions from your files. The score is not saved: it starts again when the page is reloaded.

**In the notes:** each topic gets boxes where they help: The gist, Like in real life, What it means, Slip alert and Pocket this. There are also worked solutions with every step, flow and bar diagrams, quizzes, and a word and symbol bank.

**In the HTML notes** you can also:
- move sliders in a formula and watch its result and curve change
- play a flowchart, or select a stage
- watch a concept move. The AI chooses the animation that fits the topic: neural network, backpropagation, gradient descent, line fit, clusters, attention, convolution, sampling, sorting, binary search, stack, queue, cycle, or a graph of any connected parts. The app draws it, so the AI's text is never run as code. Points and grids that the app makes up are marked as an example
- open a solution one step at a time
- answer multiple-choice questions and see if you were right (teacher edition and quiz page)
- sort a table, and point at a dotted word to see its meaning
- type answers in the student edition. They stay in that browser on that device, and nothing is sent anywhere. Not every browser keeps them for a file opened from disk.

Search and print show everything. In the PDF, a slider formula becomes a small table of values, and an animation becomes a list of its steps.

**In the PDF,** every section starts on a new page. A table or box that is too long for one page is closed on each page.

**AI can make mistakes.** The app shows this warning all the time. Check every answer, number and fact before you use or share the notes.

## Solve a question paper

Choose **Solve a paper**, then select **Solve the paper**. Each question gets the same parts, in the voice of a teacher who sits beside the student:

1. the full question, and what it wants
2. the idea you need, taught from the start
3. where this is used in the real world
4. the solution, step by step, with the reason for each step
5. the points to remember, and how marks are usually lost

The app finds questions that start with a number such as `Q1`, `Q.1`, `Question 1`, `1.` or `1)`. If it finds none, a warning asks you to check that every question is solved and that the student edition hides every solution.

The student edition keeps the question, the idea and the real-world use, and leaves space for the answer. It hides the solution, the points to remember and the common mistakes. The solutions are written by the AI, not an official answer key. If the AI does not mark a solution clearly, the student edition hides everything except the question, and a warning names the question.

**Created by NRVL Apps** is once at the end of every file. Your branding does not replace it, and the app does not save a file without it.

Anything the AI contributed is labelled **Added**. Unreadable source content is marked **[unclear]**. `coverage.txt` lists slides, pages or sections that the notes do not use, or use only partly. When an answer leaves out more than half of the words of any part, the app asks the AI once more.

## See what the AI used

**AI used**, below **Time taken**, shows the model, the number of AI calls, the tokens in and out, the speed, and the credits or cost. It includes second tries and failed runs.

- **Claude:** the cost is an estimate at list price. With a Claude plan you do not pay it for each run.
- **GitHub Copilot:** AI credits.
- **Codex:** tokens only. It does not report its model or a cost.
- **Local models and web APIs:** what the server reports.
- **Copilot copy and paste:** an estimate from the length of the text.

The app cannot show how much of your plan is left.

## Tables in pictures

A scanned page, a photo or a picture inside a file can hold a table. A blurred table is easy to misread, and one wrong number makes the whole solution wrong. So the app asks you to check it before the notes start:

1. Add your files and select **Generate notes** or **Solve the paper**. If a picture may hold a table, the app shows it.
2. Tick the pictures with a table and choose **Let the AI read them**. Each picture is one AI call and is sent to the AI you selected. You can also choose **Type them myself**, and nothing is sent.
3. Compare each table with the picture beside it. Cells that the AI could not read are marked in red. Correct them, then select **Tables are right, continue**.

- To check again later, select **Check tables** in the file list.
- The AI can misread a number without marking it. Compare every number, not only the red cells.
- A digit that you cannot read in the picture cannot be recovered. Use a sharper scan (300 DPI or more) or the original file.
- Copilot copy and paste cannot send pictures, so you type those tables. Some local and free models cannot see pictures: choose another model, or type the tables.
- The command line and the skill do not check tables in pictures. Use the app for such files.

## Free images

This option is off until you select it.

- The app uses only images that their page on Wikimedia Commons lists as **public domain** or **CC0**, with no other restriction. It checks this for each image.
- Each image has the caption "Figure 1", "Figure 2" and so on, with its address.
- The last page, **Image credits**, names each image, its creator, licence and address, and states that the notes do not claim to own it.
- The AI suggests search words and picks from the names and descriptions of what was found. It does not see the images, so check that each one fits. You can delete an image in the **Edit** tab: the numbers and credits follow.
- Search words about your topics are sent to Wikimedia Commons, and to [Openverse](https://openverse.org) when Commons is busy. Your files are not.
- Commons is often busy. The app waits and tries again, so images can add a minute or two.
- Sections with solutions get no images. When no free image fits, there is none.
- The licence is what people entered on Commons. It can be wrong, and rules differ between countries. Check it yourself before you publish or sell notes.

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

Add `--images` for free images. For a local model, use `--provider local`, and `--model NAME` if you have several. For a web API, put the key in the `NOTESMAKER_API_KEY` variable and use `--provider api --service gemini --model NAME`. The service is `gemini`, `groq`, `openrouter` or an https address.

## Known limits

- **PPT (old PowerPoint):** needs LibreOffice. Without it, save the file as PPTX first.
- **DOC (old Word):** converted with macOS `textutil`, or on Windows with LibreOffice. Images, equations and headings may be lost.
- **PDF:** equations often come out scrambled, so some may be marked [unclear]. Multi-column pages can mix lines. Drawings that are not images are not extracted.
- **Scanned PDFs and photos:** the text recognition of macOS or Windows reads them on your computer. Formulas, tables and handwriting can be wrong, and drawings are not kept. HEIC photos work only on a Mac.
- **New versions:** at the start, the app asks GitHub for the newest version. It sends nothing about you or your files. Select **Update** to see what is new, then **Update now** or **Not now**. The app downloads the new version, checks that the file is the one in the release, replaces itself and opens again. Your notes and settings stay. If something fails, the version that you have keeps working.
- **PPTX:** SmartArt, scatter-chart data and WMF, EMF or SVG pictures are marked [unclear].
- **Images:** the AI does not see them, except the pictures you let it read for tables. It places them by position and description.
- **CSV:** only the first 200 rows are used.
- **LaTeX:** Chinese, Japanese, Arabic, Indian scripts and emoji cannot be printed with pdfLaTeX here. The LaTeX shows a character code. The HTML is not affected.
- **AI mistakes:** the source references and "Added" labels are written by the AI. Check important facts before class.
- **Codex:** it runs read-only, but it can still read files on this computer. Use Claude or Copilot for files you do not trust; they run with no tools.
- **Time:** in testing, one AI call took 15 to 50 seconds on most runs, and nearly 5 minutes once. A long file needs several calls, and a few run at the same time. A call stops after 15 minutes, or after 60 minutes with a local model or web API.
- **Smaller models:** they make more mistakes and may leave content out. The app rejects near-empty notes and flags wrong arithmetic, but it cannot find a wrong explanation.
- **Sandboxed sessions:** the skill starts another AI command, so Claude Code or Codex may ask to run it outside the sandbox.

## Tests

```bash
.venv/bin/python -m pip install pytest && .venv/bin/python -m pytest tests
```

The tests use a stand-in for the AI, so they cost nothing. `samples/make_samples.py` rebuilds the made-up sample files.

## About

An NRVL Apps Product. Created by NRVL in NRVL Labs. GitHub: [princenrvl](https://github.com/princenrvl)

Open source under the [MIT License](LICENSE).

If this app helps you, please keep the line **Created by NRVL Apps** in the notes you share and in your own versions of the app. It is a request, not a licence rule: a token of appreciation for the work behind it.
