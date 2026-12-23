"""Study aids made from finished notes, with no AI call: flashcards, a scored quiz and a one-page revision sheet."""
import re
from html import escape
from pathlib import Path

from .generate import GLOSSARY, student_edition
from .render_html import HtmlRenderer
from .render_latex import PREAMBLE, LatexRenderer

WEB = Path(__file__).parent / "web"
ROOM = 5000  # characters that stay readable on one A4 page in two columns


def cards(doc):
    """[(front, back, added)] from definitions, terms and symbols. Never from a solution."""
    found = {}
    for s in student_edition(doc)["sections"]:
        for b in s["blocks"]:
            if b["type"] == "callout" and b["kind"] == "definition":
                front = b["title"].strip() or s["title"]
                found.setdefault(front.lower(), (front, b["text"], b["origin"] == "added"))
            elif b["type"] == "table" and s["title"] == GLOSSARY:
                for name, meaning in b["rows"]:
                    found.setdefault(name.strip().lower(), (name, meaning, True))
    return list(found.values())


def quizzes(doc):
    """[(topic, block, index of the right option or None)]. Only questions the AI added: a source question may be graded work."""
    norm = lambda t: re.sub(r"^\(?[a-h][.)]\s+", "", " ".join(t.lower().split())).rstrip(".")
    out = []
    for s in doc["sections"]:
        for b in s["blocks"]:
            if b["type"] == "quiz" and b["origin"] == "added":
                right = [i for i, o in enumerate(b["options"]) if norm(o) == norm(b["answer"])]
                out.append((s["title"], b, right[0] if len(right) == 1 else None))
    return out


def _short(text):
    """The first sentence, unless that would cut through math or bold text."""
    if re.search(r"\n\s*(?:[-*]|\d+[.)])\s", text):  # a list: its first sentence alone says nothing
        return " ".join(text.split())
    text = " ".join(text.split())
    for m in re.finditer(r"(?<!\d)[.!?]\s+(?=[A-Z])", text):
        first = text[:m.start() + 1]
        if m.start() > 25 and first.count(r"\(") == first.count(r"\)") and first.count("**") % 2 == 0 and first.count("`") % 2 == 0:
            return first
    return text


def sheet(doc, bank):
    """([(heading, [(label, text or formula, added)])], number left out), most useful first until the page is full."""
    groups = {"Formulas": [], "Remember": [], "Definitions": [], "Common traps": [], "Terms and symbols": []}
    seen = set()
    for s in student_edition(doc)["sections"]:
        for b in s["blocks"]:
            added = b["origin"] == "added"
            if b["type"] == "equation" and bank.get(b["latex"], True):
                groups["Formulas"].append((s["title"], b["latex"], added))
            elif b["type"] == "callout" and b["kind"] in ("takeaway", "definition", "caution"):
                name = {"takeaway": "Remember", "definition": "Definitions", "caution": "Common traps"}[b["kind"]]
                label = "" if b["kind"] == "takeaway" else b["title"].strip() or s["title"]
                groups[name].append((label, _short(b["text"]), added))
            elif b["type"] == "table" and s["title"] == GLOSSARY:
                groups["Terms and symbols"] += [(name, meaning, True) for name, meaning in b["rows"]]
    left, room, out = 0, ROOM, []
    for heading, items in groups.items():
        keep = []
        for item in items:
            key = item[0].lower() if heading in ("Definitions", "Terms and symbols") else item[1]
            if key in seen:
                continue
            seen.add(key)
            cost = 110 * (1 + item[1].count(r"\\")) if heading == "Formulas" else len(item[0]) + len(item[1]) + 15
            if cost <= room:
                room -= cost
                keep.append(item)
            else:
                left += 1
        if keep:
            out.append((heading, keep))
    return out, left


class _AnkiMath:
    """Anki draws math itself, from LaTeX between \\( and \\)."""
    def __init__(self, bank):
        self.bank = bank

    def get(self, tex, display=False):
        good = self.bank.get(tex, display)
        return good and (good[0], escape(rf"\({' '.join(good[0].split())}\)"))


def anki(doc, bank):
    """Text file for Anki's File > Import: one card per line, front, tab, back."""
    r = HtmlRenderer(doc, _AnkiMath(bank), "student", ".")
    small = " <small>(Added)</small>"
    rows = [(r.inline(f), r.inline(b) + (small if added else "")) for f, b, added in cards(doc)]
    for _, b, _ in quizzes(doc):
        options = "<ol type='a'>" + "".join(f"<li>{r.inline(o)}</li>" for o in b["options"]) + "</ol>" if b["options"] else ""
        rows.append((r.inline(b["question"]) + options, f"<b>{r.inline(b['answer'])}</b><br>{r.inline(b['explanation'])}{small}"))
    # Text is already escaped, so any " left belongs to an HTML attribute; Anki would read it as a quoted field.
    field = lambda t: re.sub(r"\s+", " ", t).replace('"', "'").replace("#", "&#35;", 1 if t.startswith("#") else 0)
    deck = " ".join(re.sub(r"\\\(|\\\)|\*\*|`|::", " ", doc["title"]).split())
    return f"#separator:tab\n#html:true\n#deck:{deck}\n" + "".join(f"{field(f)}\t{field(b)}\n" for f, b in rows)


def _page(name, doc, r, values):
    """Fill a page that shares the look of the notes."""
    look = re.search(r"<style>(.*?)</style>", (WEB / "notes.html").read_text("utf-8"), re.S)[1]
    plain = re.sub(r"\\\(|\\\)|\*\*|`", "", doc["title"])
    values = {"LOOK": look, "TITLE_TEXT": escape(plain), "TITLE": r.inline(doc["title"]), "BRAND": r.brand(), **values}
    return re.sub(r"%%(\w+)%%", lambda m: values[m[1]], (WEB / name).read_text("utf-8"))


def practice_html(doc, bank, image_dir):
    r = HtmlRenderer(doc, bank, "student", image_dir)
    tag = '<span class="added">Added</span> '
    deck = "".join(f'<li><details><summary>{r.inline(f)}</summary>{r.paras(b, tag if added else "")}</details></li>' for f, b, added in cards(doc))
    quiz = []
    for n, (topic, b, right) in enumerate(quizzes(doc), 1):
        options = "<ol class='options'>" + "".join(f"<li>{r.inline(o)}</li>" for o in b["options"]) + "</ol>" if b["options"] else ""
        quiz.append(f'<article class="quiz" data-topic="{escape(re.sub(r"[*`]", "", topic))}"{"" if right is None else f" data-right={right}"}><p class="label">Question {n} {tag}</p>'
                    f'{r.paras(b["question"])}{options}<details class="answer"><summary>Show answer</summary><p><strong>{r.inline(b["answer"])}</strong></p>{r.paras(b["explanation"])}</details></article>')
    body = (f'<section id="cards"><h2>Flashcards</h2><ol class="cards">{deck}</ol></section>' if deck else "") + \
           (f'<section id="quiz"><h2>Quiz</h2>{"".join(quiz)}</section>' if quiz else "")
    return _page("practice.html", doc, r, {"BODY": body, "PARTS": " and ".join(["Flashcards"] * bool(deck) + ["Quiz"] * bool(quiz)).capitalize()}) if body else None


def sheet_html(doc, bank, image_dir):
    groups, left = sheet(doc, bank)
    r, out = HtmlRenderer(doc, bank, "student", image_dir), []
    for heading, items in groups:
        rows = []
        for label, text, added in items:
            name = f"<strong>{r.inline(label)}{'' if heading == 'Formulas' else ':'}</strong> " if label else ""
            rows.append(f"<li>{name}{r.display(text) if heading == 'Formulas' else r.inline(text)}{'<sup>+</sup>' if added else ''}</li>")
        out.append(f"<section><h2>{heading}</h2><ul>{''.join(rows)}</ul></section>")
    return _page("sheet.html", doc, r, {"BODY": "".join(out), "LEFT": _left(left)}) if out else None


def _left(n):
    return "+ marks what is not in the source." + (f" {n} more item{'s are' if n > 1 else ' is'} in the full notes." if n else "")


def sheet_tex(doc, bank):
    """Returns (LaTeX, characters it cannot print). The page is shrunk if needed, so it is always one page."""
    groups, left = sheet(doc, bank)
    r, out = LatexRenderer(doc, bank, "student"), []
    for heading, items in groups:
        out.append(rf"{{\large\bfseries\sffamily\color{{accent}}{heading}}}\par\nobreak\smallskip\nobreak")
        for label, text, added in items:
            plus = r"\textsuperscript{+}" if added else ""
            if heading == "Formulas":
                out.append(rf"\textbf{{{r.inline(label)}}}{plus}" + r.display(text))
            else:
                out.append((rf"\textbf{{{r.inline(label)}:}} " if label else "") + r.inline(text) + plus)
        out.append(r"\medskip")
    if not groups:
        return None, set()
    body = "\n\n".join(out)
    tex = (PREAMBLE + "\\usepackage{multicol}\n\\geometry{margin=1.3cm}\n\\pagestyle{empty}\n\\setlength{\\columnsep}{18pt}\n\\begin{document}\n"
           "\\noindent\\begin{adjustbox}{max totalsize={\\textwidth}{0.99\\textheight},center}\\begin{minipage}{\\textwidth}\\small\\raggedright"
           "\\setlength{\\parskip}{3pt}\\setlength{\\abovedisplayskip}{3pt}\\setlength{\\belowdisplayskip}{3pt}\n"
           f"{r.brand(logo=False)}\\begin{{banner}}\\sffamily{{\\small REVISION SHEET}}\\par{{\\Large\\bfseries {r.inline(doc['title'])}\\par}}\\end{{banner}}\n"
           f"\\begin{{multicols}}{{2}}\n{body}\n\\end{{multicols}}\n"
           f"{{\\footnotesize\\textcolor{{quiet}}{{{_left(left)} Created by NRVL Apps}}\\par}}\n"
           "\\end{minipage}\\end{adjustbox}\n\\end{document}\n")
    return tex, r.lost
