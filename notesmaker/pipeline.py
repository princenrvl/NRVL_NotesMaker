"""The one conversion path used by both the GUI and the skill."""
import json
import re
import shutil
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path

from . import tools, web_ai
from .extract import ExtractError, extract
from .generate import GenerateError, generate, student_edition
from .inline import MathBank
from .render_html import HtmlRenderer
from .render_latex import LatexRenderer

PROVIDERS = {"claude": "claude", "codex": "codex", "local": "the local model", "api": "the web API"}  # name: how messages call it
OUTPUTS = {"latex": ("tex",), "html": ("html",), "both": ("tex", "html")}
EDITIONS = ("teacher", "student")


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


def choose(provider, service="", model="", key=""):
    """Extra arguments for convert(): claude and codex are commands; the others answer over HTTP."""
    if provider in ("claude", "codex"):
        return {}
    if provider == "local":
        found = [m for m in web_ai.local_models() if model in ("", m["model"]) and service in ("", m["address"])]
        if not found:
            raise GenerateError(web_ai.NO_LOCAL)
        service, model = found[0]["address"], found[0]["model"]
    return {"call": web_ai.writer(service, model, key)}


def convert(sources, output, provider, out_parent, progress=lambda message, fraction: None, cancel=None, **kw):
    formats = OUTPUTS[output]
    doc = generate(sources, PROVIDERS[provider], progress, cancel, **kw)
    progress("Building the files", 0.95)
    return build(doc, formats, out_parent, sources[0].image_dir, [w for s in sources for w in (f"{s.name}: {x}" for x in s.warnings)])


def build(doc, formats, out_parent, image_dir, warnings=()):
    """Render both editions into a new folder. Returns a summary for the GUI and the command line."""
    folder = new_folder(out_parent, doc["title"])
    warnings, files, lost = [*warnings, *doc.get("warnings", [])], {}, set()
    if doc["images"]:
        (folder / "images").mkdir()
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
            path.write_text(text, encoding="utf-8")
            files[f"{edition}.{fmt}"] = path.name
    if lost:
        warnings.append("LaTeX cannot print these characters, so their codes are shown instead: " + " ".join(sorted(lost)[:20]))
    if "tex" in formats:
        for edition in EDITIONS:
            with zipfile.ZipFile(folder / f"overleaf-{edition}.zip", "w", zipfile.ZIP_DEFLATED) as z:
                z.write(folder / f"notes-{edition}.tex", f"notes-{edition}.tex")
                for im in sorted((folder / "images").glob("*")):
                    z.write(im, f"images/{im.name}")
            files[f"{edition}.zip"] = f"overleaf-{edition}.zip"
            pdf, problem = compile_pdf(folder, edition)
            if pdf:
                files[f"{edition}.pdf"] = pdf.name
            elif problem:
                warnings.append(f"The {edition} LaTeX file did not compile: {problem}")
    (folder / "notes.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    (folder / "coverage.txt").write_text(coverage_text(doc["coverage"]), encoding="utf-8")
    return {"title": doc["title"], "folder": str(folder), "files": files, "warnings": warnings, "coverage": doc["coverage"],
            "compiler": bool(tools.find("pdflatex"))}


def coverage_text(c):
    lines = [f"{c['total'] - len(c['unused'])} of {c['total']} source parts are used in the notes."]
    if c["unused"]:
        lines += ["Not used:"] + [f"- {u}" for u in c["unused"]]
    if c["partly"]:
        lines += ["Partly used, much of the text is missing from the notes:"] + [f"- {u}" for u in c["partly"]]
    if c["unused_images"]:
        lines += ["Images not placed:"] + [f"- images/{u}" for u in c["unused_images"]]
    return "\n".join(lines + ["", "Based on the sources the AI listed and a word check. Check important slides yourself."]) + "\n"


def compile_pdf(folder, edition):
    """Return (pdf path, problem). Both None when no compiler is installed."""
    exe = tools.find("pdflatex")
    if not exe:
        return None, None
    name = f"notes-{edition}"
    with tempfile.TemporaryDirectory(prefix="notesmaker-") as tmp:
        shutil.copyfile(folder / f"{name}.tex", Path(tmp, f"{name}.tex"))
        if (folder / "images").is_dir():
            shutil.copytree(folder / "images", Path(tmp, "images"))
        for _ in range(3):  # contents list and longtable widths need repeat runs
            try:
                res = subprocess.run([exe, "-no-shell-escape", "-interaction=nonstopmode", "-halt-on-error", f"{name}.tex"],
                                     cwd=tmp, env=tools.child_env(), capture_output=True, timeout=180)
            except subprocess.TimeoutExpired:
                return None, "it took longer than 3 minutes."
            if res.returncode:
                log = res.stdout.decode("utf-8", "replace")
                found = re.search(r"^! .*(?:\n.*){0,3}", log, re.M)
                return None, (found[0] if found else log[-300:]).strip()
        shutil.copyfile(Path(tmp, f"{name}.pdf"), folder / f"{name}.pdf")
    return folder / f"{name}.pdf", None


def zip_all(folder):
    """Everything a teacher exports. notes.json stays out: it is the app's working copy."""
    folder = Path(folder)
    target = folder / "all-notes.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(folder.rglob("*")):
            if p.is_file() and p.suffix != ".zip" and p.name != "notes.json":
                z.write(p, p.relative_to(folder))
    return target
