"""The one conversion path used by both the GUI and the skill."""
import json
import re
import shutil
import subprocess
import tempfile
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path

from . import edit, extras, make, paste, pictures, tools, web_ai
from .brand import LOGO, signed
from .extract import ExtractError, extract
from .generate import GLOSSARY, OLD_GLOSSARY, MODEL, GenerateError, _call, generate, student_edition
from .inline import MathBank
from .render_html import HtmlRenderer
from .render_latex import LatexRenderer

PROVIDERS = {"claude": "claude", "codex": "codex", "copilot": "copilot", "paste": paste.NAME, "local": "the local model", "api": "the web API"}  # name: how messages call it
PREVIOUS = "notes-previous.json"  # the document before the last change, for Undo
OUTPUTS = {"latex": ("tex",), "html": ("html",), "both": ("tex", "html")}
EDITIONS = ("teacher", "student")
MADE = {"paper-student": "question-paper-{}-student", "paper-teacher": "marking-scheme-{}-teacher",
        "notebook-student": "practice-notebook-{}-student", "notebook-teacher": "practice-notebook-{}-teacher"}  # numbered, so an older one is never replaced
AIDS = {"cards": "flashcards", "practice": "practice", "sheet": "revision-sheet"}  # study aids; safe for students


def extract_all(files, image_dir):
    """files: [(path, shown name)]. Return (sources, errors); one bad file does not stop the others."""
    sources, errors = [], []
    for n, (path, name) in enumerate(files, 1):
        try:
            sources.append(extract(path, f"f{n}", image_dir, name))
        except ExtractError as exc:
            errors.append({"name": name, "message": str(exc)})
        except Exception as exc:  # a malformed file can break a parser in ways no list covers
            errors.append({"name": name, "message": f"This file could not be read ({type(exc).__name__}). It may be damaged."})
    return sources, errors


def new_folder(parent, title):
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:50] or "notes"
    folder = Path(parent, f"{slug}-{time.strftime('%Y%m%d-%H%M%S')}")
    folder.mkdir(parents=True)
    return folder


def choose(provider, service="", model="", key="", note=None):
    """Extra arguments for convert(): claude, codex and copilot are commands; local and api answer over HTTP. note() gets what each call used."""
    if provider in ("claude", "codex", "copilot"):
        if model and not MODEL.fullmatch(model):
            raise GenerateError("This model name cannot be used. Choose one from the list.")
        call = partial(_call, note=note, model=model)
        call.model = model  # parts that another model wrote are not reused
        return {"call": call}
    if provider == "local":
        found = [m for m in web_ai.local_models() if model in ("", m["model"]) and service in ("", m["address"])]
        if not found:
            raise GenerateError(web_ai.NO_LOCAL)
        service, model = found[0]["address"], found[0]["model"]
    return {"call": web_ai.writer(service, model, key, note)}


def convert(sources, output, provider, out_parent, progress=lambda message, fraction: None, cancel=None, brand=None, logo=None, images=False, **kw):
    formats = OUTPUTS[output]
    doc = generate(sources, PROVIDERS[provider], progress, cancel, **kw)
    if images:
        doc = pictures.add(doc, PROVIDERS[provider], sources[0].image_dir, progress, cancel, kw.get("call", _call))
    progress("Building the files", 0.95)
    return build(doc, formats, out_parent, sources[0].image_dir, [w for s in sources for w in (f"{s.name}: {x}" for x in s.warnings)], brand, logo)


def build(doc, formats, out_parent, image_dir, warnings=(), brand=None, logo=None):
    """Render both editions and the study aids into a new folder. Returns a summary for the GUI and the command line."""
    doc = {**pictures.number(doc), "brand": {**(brand or {}), "logo": bool(logo)}, "warnings": [*warnings, *doc.get("warnings", [])]}
    folder = new_folder(out_parent, doc["title"])
    warnings, files, lost = list(doc["warnings"]), {}, set()
    if doc["images"] or logo:
        (folder / "images").mkdir()
        if logo:
            shutil.copyfile(logo, folder / "images" / LOGO)
        for im in doc["images"].values():
            shutil.copyfile(Path(image_dir, im["file"]), folder / "images" / im["file"])
    bank = MathBank(doc)
    if bank.rejected:
        warnings.append(f"{len(bank.rejected)} equation(s) could not be checked and are shown as marked source text.")
    for edition in EDITIONS:
        d = doc if edition == "teacher" else student_edition(doc)
        for fmt in formats:
            if fmt == "tex":
                r = LatexRenderer(d, bank, edition)
                text = r.render()
                lost |= r.lost
            else:
                text = HtmlRenderer(d, bank, edition, folder / "images").render()
            path = folder / f"notes-{edition}.{fmt}"
            path.write_text(signed(text), encoding="utf-8")
            files[f"{edition}.{fmt}"] = path.name
    aids = {"cards.txt": extras.anki(doc, bank) if extras.cards(doc) or extras.quizzes(doc) else None}
    if "html" in formats:
        aids.update({"cards.html": extras.cards_html(doc, bank, folder / "images"), "practice.html": extras.practice_html(doc, bank, folder / "images"), "sheet.html": extras.sheet_html(doc, bank, folder / "images")})
    if "tex" in formats:
        aids["sheet.tex"], missing = extras.sheet_tex(doc, bank)
        lost |= missing
    for key, text in aids.items():
        if text:
            kind, _, ending = key.partition(".")
            path = folder / f"{AIDS[kind]}-student.{ending}"
            path.write_text(signed(text), encoding="utf-8")
            files[key] = path.name
    if lost:
        warnings.append("LaTeX cannot print these characters, so their codes are shown instead: " + " ".join(sorted(lost)[:20]))
    if "tex" in formats:
        for edition in EDITIONS:
            with zipfile.ZipFile(folder / f"overleaf-{edition}.zip", "w", zipfile.ZIP_DEFLATED) as z:
                z.write(folder / f"notes-{edition}.tex", f"notes-{edition}.tex")
                for im in sorted((folder / "images").glob("*")):
                    z.write(im, f"images/{im.name}")
            files[f"{edition}.zip"] = f"overleaf-{edition}.zip"
        for name, (pdf, problem) in compile_all(folder, {n: files[f"{n}.tex"][:-4] for n in (*EDITIONS, "sheet") if f"{n}.tex" in files}).items():
            if pdf:
                files[f"{name}.pdf"] = pdf.name
            elif problem:
                warnings.append(f"The {'revision sheet' if name == 'sheet' else name} LaTeX file did not compile: {problem}")
    (folder / "notes.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    (folder / "coverage.txt").write_text(coverage_text(doc["coverage"]), encoding="utf-8")
    return {"title": doc["title"], "folder": str(folder), "files": files, "warnings": warnings, "coverage": doc["coverage"],
            "compiler": bool(tools.find("pdflatex"))}


def library(parent):
    """[{name, title, made}] for each notes folder, newest first."""
    found = []
    for path in Path(parent).glob("*/notes.json"):
        try:
            title = json.loads(path.read_text("utf-8"))["title"]
            made = re.search(r"-(\d{8}-\d{6})$", path.parent.name)
            found.append({"name": path.parent.name, "title": str(title), "made": time.mktime(time.strptime(made[1], "%Y%m%d-%H%M%S")) if made else path.stat().st_mtime})
        except (OSError, ValueError, KeyError, TypeError):
            continue  # a folder that the app cannot open is not offered
    return sorted(found, key=lambda x: x["made"], reverse=True)


def reopen(folder):
    """The same summary that build() gave when these notes were made."""
    folder = Path(folder)
    doc, files = load_notes(folder), {}
    names = {f"{e}.{x}": f"notes-{e}.{x}" for e in EDITIONS for x in ("tex", "html", "pdf")}
    names.update({f"{e}.zip": f"overleaf-{e}.zip" for e in EDITIONS})
    names.update({f"{k}.{x}": f"{name}-student.{x}" for k, name in AIDS.items() for x in ("txt", "html", "tex", "pdf")})
    for key, name in names.items():
        if (folder / name).is_file():
            files[key] = name
    for key, name in MADE.items():  # the newest paper and notebook
        numbered = [(int(m[1]), p) for p in folder.glob(name.format("*") + ".*") if (m := re.fullmatch(name.format(r"(\d+)"), p.stem))]
        for n, p in numbered:
            if n == max(numbered)[0]:
                files[key + p.suffix] = p.name
    if not any(f"teacher.{x}" in files for x in ("tex", "html")):
        raise GenerateError("The files of these notes were moved or deleted, so they cannot be opened.")
    return {"title": doc["title"], "folder": str(folder), "files": files, "warnings": doc["warnings"], "coverage": doc["coverage"],
            "compiler": bool(tools.find("pdflatex")), "undo": (folder / PREVIOUS).is_file()}


def load_notes(folder, name="notes.json"):
    try:
        doc = json.loads(Path(folder, name).read_text("utf-8"))
    except (OSError, ValueError):
        raise GenerateError("The saved notes were moved, deleted or changed outside the app, so they cannot be edited.") from None
    doc.setdefault("units", [])  # notes made before version 2.2 do not hold their source text
    doc.setdefault("warnings", [])
    for s in doc["sections"]:
        s["title"] = GLOSSARY if s["title"] == OLD_GLOSSARY else s["title"]
    return doc


def rebuild(result, doc, brand=None, logo=None):
    """Make the files of one notes folder again from a changed document. The old files stay until the new ones are ready."""
    folder = Path(result["folder"])
    load_notes(folder)
    made = {k: v for k, v in result["files"].items() if k.split(".")[0] in MADE}  # papers and notebooks stay as they are
    formats = [f for f in ("tex", "html") if f"teacher.{f}" in result["files"]]
    with tempfile.TemporaryDirectory(prefix=".new-", dir=folder.parent) as tmp:
        new = build(doc, formats, tmp, folder / "images", brand=brand, logo=logo)
        fresh = Path(new["folder"])
        shutil.copyfile(folder / "notes.json", folder / PREVIOUS)
        (folder / "images" / LOGO).unlink(missing_ok=True)
        for p in sorted(fresh.rglob("*")):
            if p.is_file():
                target = folder / p.relative_to(fresh)
                target.parent.mkdir(exist_ok=True)
                p.replace(target)
        for name in set(result["files"].values()) - {*new["files"].values(), *made.values()}:  # such as a practice page with no questions left
            (folder / name).unlink(missing_ok=True)
    return {**new, "files": {**new["files"], **made}, "made": result.get("made", {}), "folder": str(folder), "undo": True}


def make_extra(result, kind, data, provider="claude", progress=lambda message, fraction: None, cancel=None, call=_call):
    """kind: "paper" (question paper and marking scheme) or "notebook". Adds the new files beside the notes."""
    folder, warnings = Path(result["folder"]), []
    doc, formats = load_notes(folder), [f for f in ("tex", "html") if f"teacher.{f}" in result["files"]]
    if kind == "paper":
        made, warnings = make.paper(doc, data, PROVIDERS[provider], progress, cancel, call)
        progress("Building the files", 0.9)
        texts, lost = make.paper_files(made, formats, folder / "images")
        if lost:
            warnings.append("LaTeX cannot print these characters, so their codes are shown instead: " + " ".join(sorted(lost)[:20]))
    else:
        made, warnings = make.notebook(doc, data, PROVIDERS[provider], progress, cancel, call)
        texts = make.notebook_files(made)
    n = 1
    while any(True for key, name in MADE.items() if key.startswith(kind) for _ in folder.glob(name.format(n) + ".*")):
        n += 1
    files = {k: v for k, v in result["files"].items() if not k.startswith(kind + "-")}
    for (edition, ending), text in texts.items():
        name = MADE[f"{kind}-{edition}"].format(n)
        (folder / f"{name}.{ending}").write_text(signed(text), encoding="utf-8")
        files[f"{kind}-{edition}.{ending}"] = f"{name}.{ending}"
    for edition, (pdf, problem) in compile_all(folder, {e: MADE[f"{kind}-{e}"].format(n) for e, ending in texts if ending == "tex"}).items():
        if pdf:
            files[f"{kind}-{edition}.pdf"] = pdf.name
        elif problem:
            warnings.append(f"The {'marking scheme' if edition == 'teacher' else 'question paper'} LaTeX file did not compile: {problem}")
    return {**result, "files": files, "made": {**result.get("made", {}), kind: warnings}}


def change(result, action, data, provider="claude", progress=lambda message, fraction: None, cancel=None, brand=None, logo=None, **kw):
    """action: "save" the teacher's edits, "redo" one section, or "undo" the last change."""
    folder = result["folder"]
    if action == "undo":
        doc = load_notes(folder, PREVIOUS)
    elif action == "redo":
        doc = edit.redo(load_notes(folder), int(data["index"]), str(data.get("request") or ""), PROVIDERS[provider], progress, cancel, **kw)
    else:
        doc = edit.apply(load_notes(folder), data.get("title"), data.get("sections") or [])
    progress("Building the files", 0.8)
    return rebuild(result, doc, brand, logo)


def coverage_text(c):
    lines = [f"{c['total'] - len(c['unused'])} of {c['total']} source parts are used in the notes."]
    if c["unused"]:
        lines += ["Not used:"] + [f"- {u}" for u in c["unused"]]
    if c["partly"]:
        lines += ["Partly used, much of the text is missing from the notes:"] + [f"- {u}" for u in c["partly"]]
    if c["unused_images"]:
        lines += ["Images not placed:"] + [f"- images/{u}" for u in c["unused_images"]]
    return "\n".join(lines + ["", "Based on the sources the AI listed and a word check. Check important slides yourself."]) + "\n"


def compile_all(folder, names):
    """names: {key: file name without ending}. Makes the PDFs at the same time and returns {key: (pdf path, problem)}."""
    with ThreadPoolExecutor(3) as pool:
        return dict(zip(names, pool.map(lambda name: compile_pdf(folder, name), names.values())))


def compile_pdf(folder, name):
    """Return (pdf path, problem). Both None when no compiler is installed."""
    exe = tools.find("pdflatex")
    if not exe:
        return None, None
    with tempfile.TemporaryDirectory(prefix="notesmaker-") as tmp:
        shutil.copyfile(folder / f"{name}.tex", Path(tmp, f"{name}.tex"))
        if (folder / "images").is_dir():
            shutil.copytree(folder / "images", Path(tmp, "images"))
        # The contents list and long tables need repeat runs, until the notes LaTeX keeps for itself stop changing. The first run writes no PDF.
        kept = lambda: [Path(tmp, f"{name}.{x}").read_bytes() for x in ("aux", "toc", "out") if Path(tmp, f"{name}.{x}").is_file()]
        for turn in range(4):
            before = kept()
            try:
                res = subprocess.run([exe, *(["-draftmode"] if turn == 0 else []), "-no-shell-escape", "-interaction=nonstopmode", "-halt-on-error", f"{name}.tex"],
                                     cwd=tmp, env=tools.child_env(), capture_output=True, timeout=180, **tools.QUIET)
            except subprocess.TimeoutExpired:
                return None, "it took longer than 3 minutes."
            if res.returncode:
                log = res.stdout.decode("utf-8", "replace")
                found = re.search(r"^! .*(?:\n.*){0,3}", log, re.M)
                return None, (found[0] if found else log[-300:]).strip()
            if turn and kept() == before:
                break
        shutil.copyfile(Path(tmp, f"{name}.pdf"), folder / f"{name}.pdf")
    return folder / f"{name}.pdf", None


def zip_all(folder):
    """Everything a teacher exports. The .json files stay out: they are the app's working copies."""
    folder = Path(folder)
    target = folder / "all-notes.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(folder.rglob("*")):
            if p.is_file() and p.suffix not in (".zip", ".json"):
                z.write(p, p.relative_to(folder))
    return target
