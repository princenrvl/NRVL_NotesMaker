"""Turn an uploaded file into labelled text units, tables and images.

A unit is one slide, page or section: {id, label, text, notes}. Speaker notes stay in `notes`
and are never sent to the AI. Images appear in text as [[IMAGE imgN: description]].
"""
import csv
import hashlib
import io
import os
import re
import shutil
import statistics
import subprocess
import tempfile
import zipfile
from pathlib import Path

import pdfplumber
from PIL import Image, ImageOps
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.oxml.ns import qn

from . import ocr, tools

CODE = {
    ".py": "python", ".r": "r", ".sql": "sql", ".js": "javascript", ".ts": "typescript", ".java": "java",
    ".c": "c", ".h": "c", ".cpp": "cpp", ".hpp": "cpp", ".cs": "csharp", ".go": "go", ".rs": "rust",
    ".sh": "bash", ".rb": "ruby", ".php": "php", ".swift": "swift", ".kt": "kotlin", ".scala": "scala",
    ".jl": "julia", ".m": "matlab", ".css": "css", ".json": "json", ".yaml": "yaml", ".yml": "yaml",
    ".toml": "toml", ".xml": "xml", ".tex": "latex",
}
PANDOC = {".docx": "docx", ".html": "html", ".htm": "html", ".md": "markdown", ".markdown": "markdown",
          ".ipynb": "ipynb", ".rtf": "rtf"}
MATH_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
PHOTO = (".png", ".jpg", ".jpeg", ".heic", ".webp", ".tif", ".tiff", ".bmp")
READ_BY_OCR = "was read from a picture. Formulas, tables and handwriting can be wrong, and drawings are missing, so check these parts."
CSV_ROWS = 200
OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


class ExtractError(Exception):
    """Message is shown to the user as is."""


class Source:
    def __init__(self, name, key, image_dir):
        self.name, self.key, self.image_dir = name, key, Path(image_dir)
        self.units, self.images, self.warnings = [], {}, []
        self.pages = []  # pictures of whole pages that became text: {id, file, unit}
        self._seen = {}

    def add(self, label, text, notes=""):
        text, notes = text.strip(), notes.strip()
        if text or notes:
            self.units.append({"id": f"{self.key}u{len(self.units) + 1}", "label": f"{self.name}, {label}",
                               "text": text, "notes": notes})

    def page(self, path):
        """Keep the picture of the page that was added last, so that its tables can be checked."""
        file = f"{self.key}page{len(self.pages) + 1}.jpg"
        self.image_dir.mkdir(parents=True, exist_ok=True)
        with Image.open(path) as im:
            im = im.convert("RGB")
            im.thumbnail((2400, 2400))
            im.save(self.image_dir / file, quality=92)
        self.pages.append({"id": file[:-4], "file": file, "unit": self.units[-1]["id"]})

    def warn(self, message):
        if message not in self.warnings:
            self.warnings.append(message)

    def image(self, data, alt=""):
        """Save as PNG or JPG (what pdfLaTeX accepts) and return the text marker."""
        alt = re.sub(r"[\[\]\s]+", " ", alt or "").strip() or "no description"
        digest = hashlib.sha256(data).hexdigest()
        if digest not in self._seen:
            iid = f"{self.key}img{len(self.images) + 1}"
            try:
                with Image.open(io.BytesIO(data)) as im:
                    im.load()
                    ext = "jpg" if im.format == "JPEG" else "png"
                    im.thumbnail((1600, 1600))
                    if ext == "png" and im.mode not in ("RGB", "L", "P", "RGBA"):
                        im = im.convert("RGBA")
                    elif ext == "jpg" and im.mode not in ("RGB", "L"):
                        im = im.convert("RGB")
                    self.image_dir.mkdir(parents=True, exist_ok=True)
                    im.save(self.image_dir / f"{iid}.{ext}")
            except Exception:  # Pillow raises many types for vector or damaged images
                self.warn("An image format could not be converted (often WMF, EMF or SVG). It is marked [unclear].")
                return f"[unclear: image not readable: {alt}]"
            self.images[iid] = {"file": f"{iid}.{ext}", "alt": alt}
            self._seen[digest] = iid
        return f"[[IMAGE {self._seen[digest]}: {alt}]]"


def extract(path, key, image_dir, name=None):
    path = Path(path)
    src = Source(name or path.name, key, image_dir)
    ext = Path(src.name).suffix.lower()
    if not path.is_file():
        raise ExtractError("File not found.")
    if path.stat().st_size == 0:
        raise ExtractError("This file is empty.")
    with path.open("rb") as fh:
        head = fh.read(8)
    if ext in (".docx", ".pptx") and head == OLE:
        raise ExtractError("This file is password-protected or is an old Office file with a new name. "
                           "Remove the password, or save it again in the current format.")
    if ext in (".docx", ".pptx") and not zipfile.is_zipfile(path):
        raise ExtractError(f"This {ext[1:].upper()} file is damaged and cannot be opened.")

    if ext == ".pptx":
        _pptx(path, src)
    elif ext == ".ppt":
        _ppt(path, src, head)
    elif ext == ".doc":
        _doc(path, src, head)
    elif ext == ".pdf":
        _pdf(path, src)
    elif ext in PANDOC:
        _pandoc(path, src, PANDOC[ext])
    elif ext == ".csv":
        _csv(path, src)
    elif ext in PHOTO:
        _photo(path, src, ext)
    else:
        _text(path, src, CODE.get(ext))
    if not src.units:
        raise ExtractError("No readable content was found in this file.")
    return src


# ---------- plain text, code, CSV ----------

def read_text(path):
    data = Path(path).read_bytes()
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", "replace")
    if b"\0" in data[:8192] or data[:4] == b"%PDF":
        raise ExtractError("This file type is not supported and does not contain plain text.")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace")


def _text(path, src, language):
    text = read_text(path).replace("\r\n", "\n")
    if not text.strip():
        raise ExtractError("This file contains only blank space.")
    lines = text.split("\n")
    for start in range(0, len(lines), 120):
        part = "\n".join(lines[start:start + 120])
        if part.strip():
            body = f"~~~~{language}\n{part}\n~~~~" if language else part
            src.add(f"lines {start + 1}-{min(start + 120, len(lines))}", body)


def pipe_table(rows):
    rows = [[re.sub(r"\s+", " ", str(c or "")).strip().replace("|", "\\|") for c in r] for r in rows]
    if not rows:
        return ""
    width = max(map(len, rows))
    rows = [r + [""] * (width - len(r)) for r in rows]
    lines = ["| " + " | ".join(r) + " |" for r in rows]
    return "\n".join([lines[0], "|" + " --- |" * width] + lines[1:])


def _csv(path, src):
    text = read_text(path)
    try:
        dialect = csv.Sniffer().sniff(text[:8192], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    try:
        rows = [r for r in csv.reader(io.StringIO(text), dialect) if any(c.strip() for c in r)]
    except csv.Error as exc:
        raise ExtractError(f"This CSV file could not be read: {exc}.") from exc
    if not rows:
        raise ExtractError("This CSV file has no rows.")
    total = len(rows) - 1
    if total > CSV_ROWS:
        src.warn(f"Only the first {CSV_ROWS} of {total} data rows are used.")
    src.add(f"rows 1-{min(total, CSV_ROWS)}", f"Total data rows: {total}\n\n" + pipe_table(rows[:CSV_ROWS + 1]))


# ---------- Pandoc formats ----------

def run_pandoc(args, **kw):
    exe = tools.find("pandoc")
    if not exe:
        raise ExtractError("Pandoc is needed for this file type. Get it from https://pandoc.org/installing.html")
    try:
        return subprocess.run([exe, *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180, **tools.QUIET, **kw)
    except subprocess.TimeoutExpired as exc:
        raise ExtractError("Reading this file took longer than 3 minutes, so it was stopped.") from exc


TO_MD = ("markdown-raw_html-raw_attribute-fenced_divs-bracketed_spans-header_attributes-link_attributes"
         "-smart-simple_tables-multiline_tables-native_divs-native_spans-implicit_figures")


def _pandoc(path, src, fmt):
    if fmt in ("markdown", "html") and not read_text(path).strip():
        raise ExtractError("This file contains only blank space.")
    with tempfile.TemporaryDirectory() as tmp:
        # --sandbox stops a document from pulling in other local files or web pages.
        res = run_pandoc(["--sandbox", "-f", fmt, "-t", TO_MD, "--wrap=none", "--extract-media", ".", str(Path(path).resolve())], cwd=tmp)
        if res.returncode:
            raise ExtractError("This file could not be read: " + (res.stderr.strip().splitlines() or ["unknown error"])[-1])

        def image(m):
            target = Path(tmp, m[2]).resolve()
            if target.is_relative_to(Path(tmp).resolve()) and target.is_file():
                return src.image(target.read_bytes(), m[1])
            src.warn("A linked image is not stored inside the file, so it could not be included. It is marked [unclear].")
            return f"[unclear: linked image not in file: {m[1] or m[2][:60]}]"

        text = re.sub(r"!\[([^\]]*)\]\(<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\)", image, res.stdout)
    if "[TABLE]" in text:
        src.warn("A complex table could not be read. It is marked [unclear].")
        text = text.replace("[TABLE]", "[unclear: table not readable]")
    _by_heading(text, src)


def _by_heading(text, src):
    label, buf, fence, count = "opening", [], None, 0
    for line in text.split("\n"):
        mark = re.match(r"\s*(`{3,}|~{3,})", line)
        if mark:
            if fence is None:
                fence = mark[1]
            elif mark[1].startswith(fence):
                fence = None
        head = None if fence else re.match(r"#{1,6}\s+(.+)", line)
        question = None if fence or head else re.match(r"\*\*\s*(Q(?:uestion)?\.?\s*\d+)", line)
        if question:  # exam papers often have bold question numbers and no real headings
            src.add(label, "\n".join(buf))
            count += 1
            label, buf = question[1], []
        if head:
            src.add(label, "\n".join(buf))
            count += 1
            title = re.sub(r"[*_`\\]", "", head[1]).strip()
            label, buf = f"section {count}: {title[:60]}", []
        buf.append(line)
    src.add(label if count else "whole file", "\n".join(buf))


ASKS = re.compile(r"[\s#*_]*[Qq](?:ues(?:tion)?|UES(?:TION)?)?\s*[.:-]?\s*(?:[Nn][Oo]\.?\s*)?(\d{1,3})(?!\d|\.\d|\s+(?:19|20)\d\d|\s+(?:is|are|and|to|or|carries|has|must|should)\b)()")
COUNTS = re.compile(r" {0,3}(?:#+\s+)?[*_]*(\d{1,2})\\?([.)])(?=[\s*_]|$)")
PART = re.compile(r"[\s#*_]*(?:section|part|unit|module)\b", re.I)
ADVICE = re.compile(r"[\s#*_]*(?:general\s+)?(?:instructions?|notes?|guidelines|rules)\b", re.I)


def _questions(lines, style, advice=True):
    """[(line number, question number, part of the paper)]. advice: a numbered list below "Instructions" is not a question."""
    found, last, part, fresh, mark, fence, skip, again = [], 0, "", True, None, None, 0, 0
    for i, line in enumerate(lines):
        fenced = re.match(r"\s*(`{3,}|~{3,})", line)
        if fenced:
            fence = None if fence and fenced[1].startswith(fence) else fence or fenced[1]
        if fence or fenced:
            continue
        m = style.match(line)
        if not m:
            if PART.match(line):
                part, fresh, skip = re.sub(r"\W+", " ", line).strip()[:30], True, 0
                again = 0
            elif advice and style is COUNTS and not found and ADVICE.match(line):
                skip = 1  # its list comes next
            continue
        n = int(m[1])
        if skip and n == 1:
            skip = (skip + 1) % 3  # the second list that starts at 1 holds the questions
        if skip or (mark and m[2] != mark):  # "1)" below "1." is an option or a smaller part
            continue
        if n == 1 and last and not fresh and re.match(r" {0,3}\d+[.)]  ", line):  # a Word list starts again at 1 after a table or a plain line
            n = last + 1
            again = n - 1
        elif again:
            n += again
        # shortcut: a list inside a question that has the same style and the next number is read as a question; compare indents when papers need that.
        if (fresh and (n == 1 or style is ASKS)) or (n == last + 1 if style is COUNTS else n > last):
            found.append((i, n, part))
            last, fresh, mark = n, False, m[2]
    return found


def by_question(src):
    """The units of a question paper again, one for each question: [units], True when questions were found. Changes nothing in src."""
    lines = "\n\n".join(u["text"] for u in src.units).split("\n")
    found = _questions(lines, ASKS) or _questions(lines, COUNTS) or _questions(lines, COUNTS, advice=False)
    if not found:
        return src.units, False
    out, seen = Source(src.name, src.key, src.image_dir), set()
    out.add("opening", "\n".join(lines[:found[0][0]]), "\n\n".join(f"{u['label'].split(', ')[-1]}: {u['notes']}" for u in src.units if u["notes"]))
    for (i, n, part), (end, *_) in zip(found, [*found[1:], (len(lines),)]):
        lines[i] = re.sub(r"\d+", str(n), lines[i], count=1)
        label = f"Q{n} ({part})" if n in seen and part else f"Q{n}"
        seen.add(n)
        out.add(label, "\n".join(lines[i:end]))
    return out.units, True


def _doc(path, src, head):
    if head[:5] == b"{\\rtf":
        return _pandoc(path, src, "rtf")
    if head != OLE:
        raise ExtractError("This is not a valid DOC file. Open it in Word or Pages and save it as DOCX.")
    if tools.WINDOWS:  # it has no converter of its own
        src.warn("Converted from old DOC format. Save as DOCX for best results.")
        return _office(path, "doc", "docx", lambda out: _pandoc(out, src, "docx"), "Open the file in Word, save it as DOCX, and add that file.")
    exe = shutil.which("textutil") or "/usr/bin/textutil"
    if not os.path.exists(exe):
        raise ExtractError("DOC files need macOS textutil, which was not found. Save the file as DOCX instead.")
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp, "converted.html")
        res = subprocess.run([exe, "-convert", "html", "-output", str(out), str(path)], capture_output=True, text=True, timeout=180)
        if res.returncode or not out.is_file():
            raise ExtractError("macOS could not convert this DOC file. It may be password-protected or damaged. "
                               "Open it in Word or Pages and save it as DOCX.")
        # HTML keeps tables here; textutil's DOCX output loses them.
        src.warn("Converted from old DOC format. Images, equations and heading levels may be missing. Save as DOCX for best results.")
        _pandoc(out, src, "html")


# ---------- PowerPoint ----------

def _ppt(path, src, head):
    if head != OLE:
        raise ExtractError("This is not a valid PPT file.")
    _office(path, "ppt", "pptx", lambda out: _pptx(out, src), "Open the file in PowerPoint or Keynote, save it as PPTX, and add that file.")


def _office(path, old, new, read, instead):
    """Convert an old Office file with LibreOffice and hand the result to read()."""
    exe = tools.find("soffice")
    if not exe:
        raise ExtractError(f"Old {old.upper()} files need LibreOffice, which is not installed. {instead}")
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp, f"old.{old}")
        shutil.copyfile(path, copy)
        res = subprocess.run([exe, f"-env:UserInstallation={Path(tmp, 'profile').as_uri()}", "--headless", "--convert-to", new,
                              "--outdir", tmp, str(copy)], capture_output=True, text=True, errors="replace", timeout=300, **tools.QUIET)
        out = Path(tmp, f"old.{new}")
        if not out.is_file():
            raise ExtractError(f"LibreOffice could not convert this {old.upper()} file. " + res.stderr.strip()[-200:])
        read(out)


def _omml_to_tex(elements):
    """Convert PowerPoint equations by placing them in a tiny Word file for Pandoc."""
    from lxml import etree
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = "".join(f"<w:p><w:r><w:t>EQ</w:t></w:r>{etree.tostring(e, encoding='unicode', with_tail=False)}</w:p>" for e in elements)
    rel = "http://schemas.openxmlformats.org"
    parts = {
        "[Content_Types].xml": f'<Types xmlns="{rel}/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
        "_rels/.rels": f'<Relationships xmlns="{rel}/package/2006/relationships"><Relationship Id="r1" Type="{rel}/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>',
        "word/document.xml": f'<w:document xmlns:w="{w}"><w:body>{body}</w:body></w:document>',
    }
    with tempfile.TemporaryDirectory() as tmp:
        docx = Path(tmp, "eq.docx")
        with zipfile.ZipFile(docx, "w") as z:
            for name, text in parts.items():
                z.writestr(name, text)
        res = run_pandoc(["-f", "docx", "-t", "markdown", "--wrap=none", str(docx)])
    found = [p.strip()[2:].strip() for p in res.stdout.split("\n\n") if p.strip().startswith("EQ")]
    return found if len(found) == len(elements) else [""] * len(elements)


def _pptx(path, src):
    try:
        deck = Presentation(str(path))
    except Exception as exc:  # python-pptx raises several unrelated types on damaged files
        raise ExtractError("This PPTX file is damaged or password-protected and cannot be opened.") from exc
    equations = [e for s in deck.slides for e in s._element.iter(MATH_NS + "oMath")]
    try:
        tex = dict(zip(equations, _omml_to_tex(equations))) if equations else {}
    except ExtractError:
        tex = {}

    def para(p):
        out = []
        for node in p._p.iter():
            if any(a.tag == MATH_NS + "oMath" for a in node.iterancestors()):
                continue
            if any(a.tag.endswith("}Fallback") for a in node.iterancestors()):
                continue
            if node.tag == qn("a:t"):
                out.append(node.text or "")
            elif node.tag == qn("a:br"):
                out.append(" ")
            elif node.tag == MATH_NS + "oMath":
                if not tex.get(node):
                    src.warn("An equation could not be read. It is marked [unclear].")
                out.append(f" {tex[node]} " if tex.get(node) else " [unclear: equation not readable] ")
        return "".join(out).strip()

    def frame(tf):
        lines = []
        for p in tf.paragraphs:
            text = para(p)
            if text:
                lines.append("  " * p.level + "- " + text)
        return "\n".join(lines) if len(lines) != 1 else lines[0].strip()[2:]

    def shape_text(shape):
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            return "\n\n".join(filter(None, map(shape_text, shape.shapes)))
        if getattr(shape, "has_table", False) and shape.has_table:
            return pipe_table([[" ".join(filter(None, map(para, c.text_frame.paragraphs))) for c in r.cells] for r in shape.table.rows])
        if getattr(shape, "has_chart", False) and shape.has_chart:
            try:
                plot = shape.chart.plots[0]
                rows = [["Category"] + [s.name for s in plot.series]]
                rows += [[c] + [s.values[i] for s in plot.series] for i, c in enumerate(plot.categories)]
                return "Chart data:\n\n" + pipe_table(rows)
            except Exception:  # charts without simple categories, such as scatter plots
                src.warn("A chart's data could not be read. It is marked [unclear].")
                return "[unclear: chart data not readable]"
        if hasattr(shape, "image"):
            try:
                alt = shape._element.xpath(".//p:cNvPr/@descr")
                return src.image(shape.image.blob, alt[0] if alt else "")
            except Exception:  # linked or missing picture parts
                src.warn("A linked picture is not stored in the deck. It is marked [unclear].")
                return "[unclear: linked picture not in file]"
        if shape.has_text_frame:
            return frame(shape.text_frame)
        if shape._element.tag == qn("p:graphicFrame"):
            src.warn("SmartArt or an embedded object could not be read. It is marked [unclear].")
            return "[unclear: SmartArt or embedded object not readable]"
        return ""

    for n, slide in enumerate(deck.slides, 1):
        if slide._element.get("show") == "0":
            src.warn(f"Slide {n} is hidden in the deck but was included.")
        title = slide.shapes.title
        parts = [f"# {frame(title.text_frame)}"] if title is not None and title.has_text_frame and title.text_frame.text.strip() else []
        parts += [shape_text(s) for s in slide.shapes if title is None or s.shape_id != title.shape_id]
        # python-pptx hides shapes wrapped for newer PowerPoint versions; equations usually live there.
        for choice in slide.shapes._spTree.iter("{http://schemas.openxmlformats.org/markup-compatibility/2006}Choice"):
            for sp in choice.iterchildren(qn("p:sp")):
                from pptx.shapes.autoshape import Shape
                parts.append(shape_text(Shape(sp, slide.shapes)))
        notes = slide.notes_slide.notes_text_frame.text if slide.has_notes_slide and slide.notes_slide.notes_text_frame else ""
        src.add(f"slide {n}", "\n\n".join(filter(None, parts)), notes)


# ---------- PDF ----------

def _pdf(path, src):
    from pdfminer.pdfdocument import PDFPasswordIncorrect
    try:
        pdf = pdfplumber.open(path)
    except Exception as exc:
        if isinstance(exc, PDFPasswordIncorrect) or "Password" in repr(exc):
            raise ExtractError("This PDF is password-protected. Save a copy without a password and try again.") from exc
        raise ExtractError("This PDF is damaged and cannot be opened.") from exc
    with pdf, tempfile.TemporaryDirectory(prefix="notesmaker-") as tmp:
        texts, scanned = {}, []
        for n, page in enumerate(pdf.pages, 1):
            text = _pdf_page(page, src)
            readable = re.sub(r"\[\[IMAGE.*?\]\]", "", text).strip()
            if len(readable) < 15 and page.images:
                scanned.append(n)
                page.to_image(resolution=200).original.save(Path(tmp, f"{n}.png"))
            texts[n] = text
            page.close()
        if scanned:
            try:
                texts.update(zip(scanned, ocr.read([Path(tmp, f"{n}.png") for n in scanned])))
            except ocr.OcrError as exc:
                if len(scanned) == len(texts):
                    raise ExtractError(f"This PDF is scanned: it has pictures of pages but no text. {exc}") from exc
                src.warn(f"Scanned page(s) {_pages(scanned)} were skipped. {exc}")
                texts.update(dict.fromkeys(scanned, ""))
            else:
                found, empty = [n for n in scanned if texts[n].strip()], [n for n in scanned if not texts[n].strip()]
                if not any(t.strip() for t in texts.values()):
                    raise ExtractError("This PDF is scanned, and no text was found in its pictures.")
                if found:
                    src.warn(f"The text of scanned page(s) {_pages(found)} {READ_BY_OCR}")
                if empty:
                    src.warn(f"No text was found on scanned page(s) {_pages(empty)}. They were skipped.")
        for n, text in texts.items():
            src.add(f"page {n}", text)
            if n in scanned and text.strip():
                src.page(Path(tmp, f"{n}.png"))


def _pages(numbers):
    return ", ".join(map(str, numbers))


def _photo(path, src, ext):
    """A photo or a picture of a page."""
    with tempfile.TemporaryDirectory(prefix="notesmaker-") as tmp:
        if ext == ".heic":
            if tools.WINDOWS:
                raise ExtractError("HEIC photos can be read only on a Mac. Save the photo as JPG and add that file.")
            made = Path(tmp, "photo.png")
            subprocess.run(["/usr/bin/sips", "-s", "format", "png", str(path), "--out", str(made)], capture_output=True, timeout=60)
            path = made if made.is_file() else path
        page = Path(tmp, "page.png")
        try:
            with Image.open(path) as im:
                im = ImageOps.exif_transpose(im)  # phones save the photo sideways with a note about its direction
                im.thumbnail((4000, 4000))
                im.convert("RGB").save(page)
        except Exception as exc:  # Pillow raises many types for damaged images
            raise ExtractError("This picture is damaged or its format is not supported. Save it as JPG or PNG.") from exc
        try:
            text = ocr.read([page])[0]
        except ocr.OcrError as exc:
            raise ExtractError(str(exc)) from exc
        if not text.strip():
            raise ExtractError("No text was found in this picture.")
        src.add("photo", text)
        src.page(page)
    src.warn("This file " + READ_BY_OCR)


def _pdf_page(page, src):
    tables = page.find_tables()
    blocks = []
    for t in tables:
        rows = t.extract()
        if len(rows) > 1 and max(map(len, rows)) > 1:
            blocks.append((t.bbox[1], pipe_table(rows)))
        else:
            tables = [x for x in tables if x is not t]

    def outside(o):
        cx, cy = (o["x0"] + o["x1"]) / 2, (o["top"] + o["bottom"]) / 2
        return not any(b[0] <= cx <= b[2] and b[1] <= cy <= b[3] for b in (t.bbox for t in tables))

    lines = page.filter(lambda o: o["object_type"] != "char" or outside(o)).extract_text_lines()
    sizes = [c["size"] for ln in lines for c in ln["chars"]]
    body = statistics.median(sizes) if sizes else 0
    if sum("(cid:" in ln["text"] for ln in lines) > 2:
        src.warn("Some characters in this PDF use an unreadable font. They are marked [unclear].")
    for ln in lines:
        text = re.sub(r"(\(cid:\d+\)\s*)+", "[unclear] ", ln["text"]).strip()
        big = statistics.median(c["size"] for c in ln["chars"]) > body * 1.18
        if text:
            blocks.append((ln["top"], f"\n## {text}\n" if big and len(text) < 120 else text))
    for im in page.images:
        x0, top, x1, bottom = max(im["x0"], 0), max(im["top"], 0), min(im["x1"], page.width), min(im["bottom"], page.height)
        if x1 - x0 < 40 or bottom - top < 40 or (x1 - x0) * (bottom - top) > 0.9 * page.width * page.height:
            continue
        buf = io.BytesIO()
        page.crop((x0, top, x1, bottom), strict=False).to_image(resolution=200).original.save(buf, "PNG")
        blocks.append((top, src.image(buf.getvalue(), f"figure on page {page.page_number}")))
    return "\n".join(t for _, t in sorted(blocks, key=lambda b: b[0])).strip()
