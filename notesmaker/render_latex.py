"""Shared notes document -> one .tex file for pdfLaTeX, using only packages in standard TeX Live."""
import re
import unicodedata

from .brand import LOGO
from .animate import steps as stages
from .explore import points
from .generate import ANIMATE, CALLOUTS, EXPLORE, QUIZ, WORKED, box_title, new_page, reading_guide
from .inline import parse, pieces
from .pictures import DECLARATION, TITLE, credits

_MATH = dict(zip("αβγδεζηθικλμνξπρστυφχψωΓΔΘΛΞΠΣΥΦΨΩ", (
    "alpha beta gamma delta varepsilon zeta eta theta iota kappa lambda mu nu xi pi rho sigma tau upsilon varphi chi psi omega "
    "Gamma Delta Theta Lambda Xi Pi Sigma Upsilon Phi Psi Omega").split()))
_MATH.update({
    "ϵ": "epsilon", "ϕ": "phi", "ς": "varsigma", "µ": "mu", "×": "times", "÷": "div", "±": "pm", "∓": "mp", "·": "cdot", "⋅": "cdot",
    "∗": "ast", "∘": "circ", "≤": "leq", "≥": "geq", "≠": "neq", "≈": "approx", "≡": "equiv", "∼": "sim", "≅": "cong", "∝": "propto",
    "≪": "ll", "≫": "gg", "∞": "infty", "∂": "partial", "∇": "nabla", "∑": "sum", "∏": "prod", "∫": "int", "√": "surd",
    "∈": "in", "∉": "notin", "∋": "ni", "⊂": "subset", "⊃": "supset", "⊆": "subseteq", "⊇": "supseteq", "∪": "cup", "∩": "cap",
    "∅": "emptyset", "∀": "forall", "∃": "exists", "¬": "neg", "∧": "wedge", "∨": "vee", "⊕": "oplus", "⊗": "otimes", "⊥": "perp",
    "∥": "parallel", "∣": "mid", "→": "rightarrow", "←": "leftarrow", "↔": "leftrightarrow", "⇒": "Rightarrow", "⇐": "Leftarrow",
    "⇔": "Leftrightarrow", "↦": "mapsto", "↑": "uparrow", "↓": "downarrow", "⟶": "longrightarrow", "⟨": "langle", "⟩": "rangle",
    "⌊": "lfloor", "⌋": "rfloor", "⌈": "lceil", "⌉": "rceil", "ℓ": "ell", "′": "prime", "✓": "checkmark", "✔": "checkmark",
    "∴": "therefore", "⋯": "cdots", "⋮": "vdots", "⋱": "ddots", "★": "star", "△": "triangle", "■": "blacksquare", "□": "square",
})
_MATH_RAW = {"ℝ": r"\mathbb{R}", "ℕ": r"\mathbb{N}", "ℤ": r"\mathbb{Z}", "ℚ": r"\mathbb{Q}", "ℂ": r"\mathbb{C}", "𝔼": r"\mathbb{E}",
             "−": "-", "✗": r"\times", "✘": r"\times"}
_TEXT = {
    "\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "$": r"\$", "&": r"\&", "#": r"\#", "%": r"\%", "_": r"\_",
    "^": r"\textasciicircum{}", "~": r"\textasciitilde{}", "–": "--", "—": "---", "‒": "--", "―": "---", "‐": "-", "‑": "-",
    "‘": "`", "’": "'", "“": "``", "”": "''", "‚": ",", "„": ",{},", "…": r"\ldots{}", "•": r"\textbullet{}", "‣": r"\textbullet{}",
    "▪": r"\textbullet{}", "●": r"\textbullet{}", "€": r"\texteuro{}", "°": r"\textdegree{}", "™": r"\texttrademark{}", "₹": "Rs.",
    "†": r"\textdagger{}", "\u00a0": "~", "\u202f": "~", "\u2009": " ", "\u200a": " ", "\u2003": " ", "\u2002": " ", "№": "No.",
    "\u200b": "", "\u200c": "", "\u200d": "", "\u2060": "", "\ufeff": "", "\u00ad": "", "\ufe0f": "", "\ufe0e": "", "\u2028": " ", "\u2029": " ",
}
_PLAIN = set("¡¿«»§¶©®£¥æÆøØßœŒłŁđĐðÐþÞıŋŊ")
_CODE = {"\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-", "…": "...", "\u00a0": " ", "•": "*"}
_SUP = {c: ("textsuperscript", d) for c, d in zip("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻ⁿ", "0123456789+-n")}
_SUP.update({c: ("textsubscript", d) for c, d in zip("₀₁₂₃₄₅₆₇₈₉₊₋", "0123456789+-")})


def math_chars(tex):
    """Replace Unicode symbols inside a formula with LaTeX commands."""
    out = []
    for c in unicodedata.normalize("NFC", tex):
        if c in _MATH:
            out.append(f"\\{_MATH[c]} ")
        elif c in _MATH_RAW:
            out.append(_MATH_RAW[c] + " ")
        elif c in _SUP:
            out.append(f"{'^' if _SUP[c][0] == 'textsuperscript' else '_'}{{{_SUP[c][1]}}}")
        elif c in "’‘":
            out.append("'")
        elif c in _TEXT and not c.isascii():
            out.append({"…": r"\ldots ", "–": "-", "—": "-"}.get(c, " "))
        else:
            out.append(c)
    return "".join(out)


def _char(c, table, lost):
    if c in table:
        return table[c]
    if c.isascii():
        return c if c.isprintable() or c == "\n" else " "
    if c in _MATH:
        return rf"\ensuremath{{\{_MATH[c]}}}" + (r"\allowbreak{}" if c in "→←↔⇒⇐⇔⟶" else "")  # a chain of arrows must be able to wrap
    if c in _MATH_RAW:
        return rf"\ensuremath{{{_MATH_RAW[c]}}}"
    if c in _SUP:
        return "\\%s{%s}" % _SUP[c]
    if table is _CODE and c in _TEXT:
        return _TEXT[c]
    if c in _PLAIN or ("\u00c0" <= c <= "\u017f" and len(unicodedata.normalize("NFD", c)) == 2):
        return c
    if "\u2500" <= c <= "\u257f":
        return "-" if c in "─━═╌┄" else "|" if c in "│┃║" else "+"
    simple = unicodedata.normalize("NFKC", c)
    if simple != c:
        return "".join(_char(s, table, lost) for s in simple)
    lost.add(c)
    return f"[U+{ord(c):04X}]"


def escape(text, lost=None):
    lost = set() if lost is None else lost
    text = unicodedata.normalize("NFC", text)
    # Break pairs that LaTeX fonts would join, such as -- and <<, before single characters are replaced.
    out = [_char(c, _TEXT, lost) + ("{}" if c in "-<>,`'" and text[i + 1:i + 2] == c else "") for i, c in enumerate(text)]
    return "".join(out)


def escape_code(text, lost=None):
    """For fvextra Verbatim with commandchars=\\{}: only those three characters are special."""
    lost = set() if lost is None else lost
    return "".join(_char(c, _CODE, lost) for c in unicodedata.normalize("NFC", text.expandtabs(4)))


PREAMBLE = r"""% Made with NRVL_NotesMaker. Compile with pdfLaTeX (twice, so the contents list is filled in).
\documentclass[11pt,a4paper]{article}
\usepackage[T1]{fontenc}
\usepackage[utf8]{inputenc}
\usepackage{lmodern}
\usepackage[margin=2.4cm]{geometry}
\usepackage{amsmath,amssymb}
\usepackage{graphicx}
\usepackage{adjustbox}
\usepackage[table]{xcolor}
\usepackage{booktabs,longtable,array}
\usepackage{enumitem}
\usepackage{fvextra}
\usepackage[breakable,skins]{tcolorbox}
\usepackage[nobottomtitles*]{titlesec}
\usepackage{fancyhdr}
\usepackage{needspace}
\usepackage[hidelinks]{hyperref}

\definecolor{accent}{HTML}{0F766E}
\definecolor{mid}{HTML}{3B4BA0}
\definecolor{dusk}{HTML}{8A2A6B}
\definecolor{quiet}{HTML}{525B66}
\setlength{\parindent}{0pt}
\setlength{\parskip}{6pt plus 2pt}
\setlength{\emergencystretch}{3em}
\setlist{topsep=3pt,itemsep=3pt,parsep=0pt}

\DefineVerbatimEnvironment{codelisting}{Verbatim}{breaklines,breakanywhere,fontsize=\small,frame=lines,framesep=6pt,
  rulecolor=\color{quiet},commandchars=\\\{\}}
% Two colours per kind of box: its title bar fades from the first to the second.
\definecolor{intuition}{HTML}{0F766E}\definecolor{intuition2}{HTML}{0E5A8A}
\definecolor{analogy}{HTML}{3F6212}\definecolor{analogy2}{HTML}{0F6B5C}
\definecolor{definition}{HTML}{5B21B6}\definecolor{definition2}{HTML}{3730A3}
\definecolor{caution}{HTML}{9A3412}\definecolor{caution2}{HTML}{B4232A}
\definecolor{takeaway}{HTML}{7A1F5C}\definecolor{takeaway2}{HTML}{B0305A}
\definecolor{note}{HTML}{475569}\definecolor{note2}{HTML}{334155}
\definecolor{worked}{HTML}{1E3A5F}\definecolor{worked2}{HTML}{1D5FBF}
% A box that must continue on the next page is closed on both pages.
\tcbset{closed/.style={enhanced,breakable,skin first=enhanced,skin middle=enhanced,skin last=enhanced,before skip=10pt,after skip=10pt}}
\newtcolorbox{callout}[3][]{closed,colback=#2!4,colframe=#2,boxrule=0.6pt,arc=5pt,coltitle=white,fonttitle=\bfseries\sffamily\small,
  toptitle=1.5pt,bottomtitle=1.5pt,title style={left color=#2,right color=#22},title={#3},#1}
\newtcolorbox{banner}{enhanced,colback=accent,frame hidden,arc=8pt,boxsep=10pt,coltext=white,after skip=16pt,
  interior style={left color=accent,right color=dusk,middle color=mid},
  underlay={\begin{tcbclipinterior}\foreach \r in {1,...,7}\draw[white,opacity=0.2,line width=0.8pt] (interior.south east) circle (0.75*\r cm);\end{tcbclipinterior}}}
\newtcolorbox{flowstep}{enhanced,colback=accent!5,colframe=accent,boxrule=0.6pt,arc=5pt,width=0.82\linewidth,
  center,boxsep=2pt,before skip=2pt,after skip=2pt}
\newtcbox{\numbertile}{on line,enhanced,frame hidden,arc=4pt,boxsep=1pt,left=5pt,right=5pt,top=3pt,bottom=3pt,coltext=white,
  interior style={left color=accent,right color=mid}}
\newcommand{\fade}{\tikz\shade[left color=accent,right color=dusk,middle color=mid] (0,0) rectangle (\linewidth,1.6pt);}
% Table: caption, columns, heading row, rows. Kept on one page unless it is long. A long one is closed on each page and repeats its heading.
\newsavebox{\tablebox}
\newcommand{\tablerule}{\specialrule{1pt}{0pt}{0pt}}
\newcommand{\notetable}[4]{\arrayrulecolor{accent}%
  \sbox{\tablebox}{\begin{tabular}{#2}\tablerule #3#4\tablerule\end{tabular}}%
  \ifdim\dimexpr\ht\tablebox+\dp\tablebox\relax<0.6\textheight
    {\centering#1\usebox{\tablebox}\par}%
  \else
    \Needspace{9\baselineskip}{\centering#1}%
    \begin{longtable}{#2}\tablerule #3\endhead\tablerule\endfoot #4\end{longtable}%
  \fi}
\newcommand{\flowarrow}{{\centering\textcolor{accent}{\(\downarrow\)}\par}}
\newcommand{\step}[1]{\textcolor{worked}{\textbf{\textsf{Step #1.}}} }
\newcommand{\blanklines}{\rule{0pt}{22pt}\hrulefill\par\rule{0pt}{22pt}\hrulefill\par\rule{0pt}{22pt}\hrulefill\par
  \rule{0pt}{22pt}\hrulefill\par\rule{0pt}{22pt}\hrulefill\par}
\titleformat{\section}{\Large\bfseries\sffamily\color{accent}}{\numbertile{\thesection}}{0.6em}{}[{\vspace{-9pt}\fade}]
\titleformat{\subsection}{\large\bfseries\sffamily}{\thesubsection}{0.7em}{}
\setlength{\headheight}{15pt}
\pagestyle{fancy}
\fancyhf{}
\fancyfoot[C]{\thepage}
\fancyfoot[R]{\footnotesize\sffamily\textcolor{quiet}{Created by NRVL Apps}}
\hypersetup{pdfcreator={Created by NRVL Apps}}
\newtcolorbox{selfcheck}[2][]{closed,colback=white,colframe=mid,boxrule=0.6pt,arc=5pt,
  title style={left color=mid!16,right color=dusk!16},coltitle=black,fonttitle=\bfseries\sffamily\small,title={#2},#1}
\newcommand{\added}{\textnormal{\footnotesize\fcolorbox{accent}{white}{\textcolor{accent}{Added}}}}
\newcommand{\unclear}[1]{\textcolor{red!65!black}{\textbf{#1}}}
\newcommand{\sourceline}[1]{{\small\textcolor{quiet}{Source: #1}\par}}
% Shows the image, or a labelled box when the images folder was not uploaded.
\newcommand{\noteimage}[2]{\begin{center}%
  \IfFileExists{#1}{\adjustbox{max width=0.9\linewidth,max height=0.4\textheight}{\includegraphics{#1}}}%
  {\fbox{\parbox{0.8\linewidth}{\centering\vspace{1.2cm}Image not found: \texttt{\detokenize{#1}}\\[4pt]
    \small Upload the images folder next to this file.\vspace{1.2cm}}}}\\[4pt]
  {\small #2}\end{center}}
"""


class LatexRenderer:
    def __init__(self, doc, bank, edition):
        self.doc, self.bank, self.edition, self.lost = doc, bank, edition, set()

    def inline(self, text):
        out = []
        for kind, v in parse(text):
            if kind == "text":
                out.append(escape(v, self.lost))
            elif kind == "code":
                out.append(r"\texttt{" + re.sub(r"(\\_|\\textbackslash\{\}|[./(,=])", r"\1\\allowbreak{}", escape(v, self.lost)) + "}")
            elif kind == "math":
                good = self.bank.get(v)
                out.append(f"${good[0]}$" if good else rf"\texttt{{{escape(v, self.lost)}}} \unclear{{[unclear]}}")
            elif kind == "unclear":
                out.append(rf"\unclear{{{self.inline_list(v)}}}")
            else:
                out.append(("\\textbf{%s}" if kind == "bold" else "\\emph{%s}") % self.inline_list(v))
        return re.sub(r"\n\s*\n", "\n", "".join(out))

    def inline_list(self, tokens):
        out = []
        for kind, v in tokens:
            raw = {"code": "`%s`", "math": r"\(%s\)", "bold": "%s", "italic": "%s"}.get(kind, "%s")
            out.append(self.inline_list(v) if isinstance(v, list) else self.inline(raw % v))
        return "".join(out)

    def text(self, value):
        return "\n\n".join(self.inline(v) if kind == "p" else self.items("itemize" if kind == "ul" else "enumerate", v, "" if kind in ("ul", 1) else f"[start={kind}]") for kind, v in pieces(value))

    def items(self, env, items, option=""):
        return f"\\begin{{{env}}}{option}\n" + "\n".join(r"\item {}" + self.inline(i) for i in items) + f"\n\\end{{{env}}}"

    @staticmethod
    def whole(*texts, extra=0):
        """Option that keeps a box on one page. Only for a box that is surely shorter than a page: a longer one would run off it."""
        return "[unbreakable]" if extra + sum(len(line) / 75 + 1 for t in texts for line in t.split("\n")) < 26 else ""

    def block(self, b):
        t = b["type"]
        tag = r"\added{} " if b["origin"] != "source" else ""
        if t == "blank":
            return "\\begin{selfcheck}{Your answer}\n\\blanklines\n\\end{selfcheck}"
        if t == "worked":
            return self.worked(b, tag)
        if t == "flow":
            steps = [f"\\begin{{flowstep}}\n\\textbf{{{i}. {self.inline(s['label'])}}}" + (r"\\ " + self.inline(s["detail"]) if s["detail"].strip() else "")
                     + "\n\\end{flowstep}" for i, s in enumerate(b["steps"], 1)]
            body = f"{{\\centering\\textbf{{{self.inline(b['title'])}}} {tag}\\par}}\n" + "\n\\flowarrow\n".join(steps)
            short = self.whole(*(s["label"] + s["detail"] for s in b["steps"]), extra=len(steps))
            return f"\\begin{{minipage}}{{\\linewidth}}\n{body}\n\\end{{minipage}}" if short else "\\Needspace{9\\baselineskip}\n" + body
        if t == "bars":
            top = max(b["values"])
            rows = "\n".join(rf"{{}}{self.inline(n)} & \textcolor{{accent}}{{\rule{{{0.45 * v / top:.3f}\linewidth}}{{9pt}}}} {v:g} \\" for n, v in zip(b["labels"], b["values"]))
            return (f"{{\\centering\\textbf{{{self.inline(b['title'])}}} {tag}\\par\\nobreak\n"
                    f"\\begin{{tabular}}{{>{{\\raggedleft\\arraybackslash}}p{{0.3\\linewidth}}p{{0.6\\linewidth}}}}\n{rows}\n\\end{{tabular}}\\par}}")
        if t == "paragraph":
            return tag + self.text(b["text"])
        if t == "subheading":
            return (r"\clearpage" if new_page(b) else "") + rf"\subsection{{{self.inline(b['text'])}}}"
        if t == "list":
            if not b["items"]:
                return ""
            return (tag + "\n" if tag else "") + self.items("enumerate" if b["ordered"] else "itemize", b["items"])
        if t == "code":
            label = " ".join(filter(None, [tag, rf"{{\small\textcolor{{quiet}}{{{escape(b['language'])}}}}}" if b["language"] else ""]))
            return (label + "\n" if label else "") + "\\begin{codelisting}\n" + escape_code(b["text"].strip("\n"), self.lost) + "\n\\end{codelisting}"
        if t == "table":
            return self.table(b, tag)
        if t == "explore":  # paper has no sliders: show what the first one does
            rest = ", ".join(f"{i['name']} = {i['start']:g}" for i in b["inputs"][1:])
            values = {"header": [b["inputs"][0]["name"], b["result"]], "rows": [[f"{x:g}", f"{y:.4g}"] for x, y in points(b)], "caption": f"With {rest}" if rest else ""}
            return (f"\\begin{{selfcheck}}[unbreakable]{{{EXPLORE}: {self.inline(b['title'])} {tag}}}\n" + (self.display(b["latex"]) if b["latex"].strip() else "")
                    + f"\n\n{self.table(values, '')}\n\n\\medskip {self.text(b['notice'])}\n\\end{{selfcheck}}")
        if t == "animate":  # paper does not move: tell the same steps
            says = stages(b)
            return (f"\\begin{{selfcheck}}{self.whole(*says, b['notice'], extra=len(says))}{{{ANIMATE}: {self.inline(b['title'])} {tag}}}\n"
                    + self.items("enumerate", says) + f"\n\n{self.text(b['notice'])}\n\\end{{selfcheck}}")
        if t == "equation":
            return tag + self.display(b["latex"])
        if t == "image":
            im = self.doc["images"][b["image_id"]]
            if "figure" in im:  # a free image from the web: only its number and address, the rest is on the last page
                return rf"\noteimage{{images/{im['file']}}}{{Figure {im['figure']}: \url{{{im['credit']['url']}}}}}"
            return rf"\noteimage{{images/{im['file']}}}{{{tag}{self.inline(b['caption'] or im['alt'])}}}"
        if t == "callout":
            title = CALLOUTS[b["kind"]][0] + (": " + self.inline(box_title(b)) if box_title(b) else "")
            return f"\\begin{{callout}}{self.whole(b['text'])}{{{b['kind']}}}{{{title} {tag}}}\n{self.text(b['text'])}\n\\end{{callout}}"
        return self.quiz(b, tag)

    def display(self, tex):
        good = self.bank.get(tex, True)
        if not good:
            return r"\unclear{[unclear equation]}" + "\n\\begin{codelisting}\n" + escape_code(tex, self.lost) + "\n\\end{codelisting}"
        return "\n\\[\\adjustbox{max width=\\linewidth}{$\\displaystyle " + good[0] + "$}\\]"

    def worked(self, b, tag):
        body = [self.text(b["problem"])]
        for i, s in enumerate(b["steps"], 1):
            body.append(rf"\step{{{i}}}" + self.text(s["text"]) + (self.display(s["latex"]) if s["latex"].strip() else ""))
        body.append(r"\textbf{Answer:} " + self.text(b["answer"]))
        if b["check"].strip():
            body.append(r"\textbf{Check:} " + self.text(b["check"]))
        short = self.whole(b["problem"], b["answer"], b["check"], *(s["text"] for s in b["steps"]), extra=3 * sum(bool(s["latex"].strip()) for s in b["steps"]))
        return f"\\begin{{callout}}{short}{{worked}}{{{WORKED}: {self.inline(box_title(b))} {tag}}}\n" + "\n\n".join(body) + "\n\\end{callout}"

    def quiz(self, b, tag):
        body = self.text(b["question"])
        if b["options"]:
            body += "\n\\begin{itemize}\n" + "\n".join(rf"\item[({chr(97 + i % 26)})] " + self.inline(o) for i, o in enumerate(b["options"])) + "\n\\end{itemize}"
        if b["answer"] is None:
            body += "\n\n\\textbf{Your answer:}\\\\[14pt]\\hrulefill\\\\[14pt]\\hrulefill"
        else:
            body += "\n\n\\textbf{Answer:} " + self.inline(b["answer"])
            if b["explanation"].strip():
                body += "\n\n" + self.text(b["explanation"])
        return f"\\begin{{selfcheck}}{self.whole(b['question'], b['answer'] or '', b['explanation'] or '', *b['options'], extra=4)}{{{QUIZ} {tag}}}\n{body}\n\\end{{selfcheck}}"

    def table(self, b, tag):
        # The leading {} in each row stops a cell such as "[0, 1]" being read as an option of the line break.
        rows = [r for r in [b["header"], *b["rows"]] if r]
        n = max(map(len, rows), default=0)
        if not n:
            return ""
        rows = [r + [""] * (n - len(r)) for r in rows]
        need = [min(max(max(len(r[i]) for r in rows), 6), 45) + 3 for i in range(n)]
        scale = min(1.0, sum(need) / 70)  # keep small tables narrow
        # Each column fits its longest word; the space for that comes from columns that have more than they need.
        least = [(min(max(len(w) for r in rows for w in (r[i].split() or [""])), 25) + 4) / 75 for i in range(n)]
        widths = [max(w / sum(need) * scale, m) for w, m in zip(need, least)]
        if sum(widths) > 1:
            spare = max(0, 1 - sum(least)) / max(sum(widths) - sum(least), 1e-9)
            widths = [m + (w - m) * spare for w, m in zip(widths, least)]
            widths = [w / max(sum(widths), 1) for w in widths]
        spec = "".join(rf">{{\raggedright\arraybackslash}}p{{\dimexpr {w:.3f}\linewidth-2\tabcolsep\relax}}" for w in widths)
        line = lambda r, f="%s": "{}" + " & ".join(f % self.inline(c) for c in r) + r" \\"
        head = r"\rowcolor{accent}" + line(rows.pop(0), r"\textcolor{white}{\textbf{%s}}") + "\n" if b["header"] else ""
        body = "\n".join((r"\rowcolor{accent!6}" if i % 2 else "") + line(r) for i, r in enumerate(rows)) + "\n"
        cap = rf"{{\small {tag}{self.inline(b['caption'])}\par}}\nobreak\smallskip\nobreak" if b["caption"].strip() or tag else ""
        size = r"\scriptsize" if n > 8 else r"\footnotesize" if n > 5 else r"\normalsize"
        return f"{{{size}\\renewcommand{{\\arraystretch}}{{1.25}}\n\\notetable{{{cap}}}{{{spec}}}{{%\n{head}}}{{%\n{body}}}}}"

    def brand(self, logo=True):
        b = self.doc.get("brand") or {}
        lines = [rf"{{\large\bfseries {escape(b['college'], self.lost)}}}" if b.get("college") else "",
                 escape(" · ".join(filter(None, [b.get("course"), b.get("teacher")])), self.lost)]
        text = r"\\ ".join(filter(None, lines))
        image = rf"\IfFileExists{{images/{LOGO}}}{{\adjustbox{{valign=c,max height=1.6cm,max width=5cm}}{{\includegraphics{{images/{LOGO}}}}}\hspace{{12pt}}}}{{}}" if logo and b.get("logo") else ""
        if not text and not image:
            return ""
        return rf"{{\noindent\sffamily {image}\begin{{minipage}}[c]{{0.65\linewidth}}\raggedright {text}\end{{minipage}}\par}}\medskip" + "\n\n"

    def render(self):
        title, edition = self.inline(self.doc["title"]), "Teacher edition" if self.edition == "teacher" else "Student edition"
        head = title if len(self.doc["title"]) < 60 else "Study notes"
        out = [PREAMBLE + rf"\fancyhead[L]{{\small\sffamily {head}}}" + "\n" + rf"\fancyhead[R]{{\small\sffamily {edition}}}", r"\begin{document}", self.brand(),
               rf"\begin{{banner}}\sffamily{{\small STUDY NOTES}}\par\smallskip{{\Huge\bfseries\raggedright {title}\par}}\medskip {edition}\end{{banner}}"]
        guide = reading_guide(self.doc)
        if guide:
            out.append(r"\textbf{Colour key.} " + "; ".join(rf"\textcolor{{{k}}}{{\textbf{{{label}}}}} is {what}" for k, label, what in guide)
                       + r". \added{} marks anything that is not in the source.")
        out += [r"\tableofcontents", r"\medskip"]
        for s in self.doc["sections"]:
            out.append(rf"\clearpage\section{{{self.inline(s['title'])}}}")
            if s["sources"]:
                out.append(rf"\sourceline{{{escape('; '.join(s['sources']), self.lost)}}}")
            out += [self.block(b) for b in s["blocks"]]
            for n in s["notes"]:
                body = "\n\n".join(escape(p, self.lost) for p in re.split(r"[\n\v]+", n["text"]) if p.strip())
                out.append(f"\\begin{{selfcheck}}{{Speaker notes (teacher only): {escape(n['label'], self.lost)}}}\n{body}\n\\end{{selfcheck}}")
        listed = credits(self.doc)
        if listed:
            def safe(text, other=""):  # a name that LaTeX cannot print would show as codes
                lost = set()
                shown = escape(text, lost)
                return other if lost else shown
            out += [rf"\clearpage\section{{{TITLE}}}", r"\begin{itemize}\raggedright",
                    *(rf"\item \textbf{{Figure {f}.}} {safe('“' + c['title'] + '”', 'Image')} by {safe(c['creator'], 'the creator named on the page of the image')}. {c['licence']}, checked on {c['date']}. \url{{{c['url']}}}" for f, c in listed),
                    r"\end{itemize}", safe(DECLARATION)]
        out += [r"\bigskip\begin{center}\small\textcolor{quiet}{Created by NRVL Apps}\end{center}", r"\end{document}"]
        return "\n\n".join(filter(None, out)) + "\n"
