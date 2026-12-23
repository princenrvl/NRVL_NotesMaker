"""Shared notes document -> one .tex file for pdfLaTeX, using only packages in standard TeX Live."""
import re
import unicodedata

from .inline import parse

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
        return rf"\ensuremath{{\{_MATH[c]}}}"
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
\usepackage{xcolor}
\usepackage{booktabs,longtable,array}
\usepackage{fvextra}
\usepackage[breakable,skins]{tcolorbox}
\usepackage[hidelinks]{hyperref}

\definecolor{accent}{HTML}{0F766E}
\definecolor{quiet}{HTML}{525B66}
\setlength{\parindent}{0pt}
\setlength{\parskip}{6pt plus 2pt}
\setlength{\emergencystretch}{3em}

\DefineVerbatimEnvironment{codelisting}{Verbatim}{breaklines,breakanywhere,fontsize=\small,frame=lines,framesep=6pt,
  rulecolor=\color{quiet},commandchars=\\\{\}}
\newtcolorbox{callout}[1]{enhanced,breakable,colback=accent!4,colframe=accent,boxrule=0.5pt,arc=2pt,
  colbacktitle=accent!14,coltitle=black,fonttitle=\bfseries,title={#1},before skip=10pt,after skip=10pt}
\newtcolorbox{selfcheck}[1]{enhanced,breakable,colback=white,colframe=quiet,boxrule=0.5pt,arc=2pt,
  colbacktitle=quiet!12,coltitle=black,fonttitle=\bfseries,title={#1},before skip=10pt,after skip=10pt}
\newcommand{\added}{\textnormal{\footnotesize\textcolor{accent}{\fbox{Added}}}}
\newcommand{\unclear}[1]{\textcolor{red!65!black}{\textbf{#1}}}
\newcommand{\sourceline}[1]{{\small\textcolor{quiet}{Source: #1}\par}}
% Shows the image, or a labelled box when the images folder was not uploaded.
\newcommand{\noteimage}[2]{\begin{center}%
  \IfFileExists{#1}{\adjustbox{max width=0.9\linewidth,max height=0.4\textheight}{\includegraphics{#1}}}%
  {\fbox{\parbox{0.8\linewidth}{\centering\vspace{1.2cm}Image not found: \texttt{\detokenize{#1}}\\[4pt]
    \small Upload the images folder next to this file.\vspace{1.2cm}}}}\\[4pt]
  {\small #2}\end{center}}
"""

KIND = {"definition": "Definition", "example": "Example", "note": "Note", "caution": "Take care"}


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
                out.append(rf"\unclear{{{escape(v, self.lost)}}}")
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
        return "\n\n".join(self.inline(p) for p in re.split(r"\n\s*\n", value.strip()))

    def block(self, b):
        t = b["type"]
        tag = r"\added{} " if b["origin"] == "added" else ""
        if t == "paragraph":
            return tag + self.text(b["text"])
        if t == "subheading":
            return rf"\subsection{{{self.inline(b['text'])}}}"
        if t == "list":
            if not b["items"]:
                return ""
            env = "enumerate" if b["ordered"] else "itemize"
            items = "\n".join(r"\item {}" + self.inline(i) for i in b["items"])
            return (tag + "\n" if tag else "") + f"\\begin{{{env}}}\n{items}\n\\end{{{env}}}"
        if t == "code":
            label = " ".join(filter(None, [tag, rf"{{\small\textcolor{{quiet}}{{{escape(b['language'])}}}}}" if b["language"] else ""]))
            return (label + "\n" if label else "") + "\\begin{codelisting}\n" + escape_code(b["text"].strip("\n"), self.lost) + "\n\\end{codelisting}"
        if t == "table":
            return self.table(b, tag)
        if t == "equation":
            good = self.bank.get(b["latex"], True)
            if not good:
                return rf"{tag}\unclear{{[unclear equation]}}" + "\n\\begin{codelisting}\n" + escape_code(b["latex"], self.lost) + "\n\\end{codelisting}"
            return tag + "\n\\[\\adjustbox{max width=\\linewidth}{$\\displaystyle " + good[0] + "$}\\]"
        if t == "image":
            im = self.doc["images"][b["image_id"]]
            return rf"\noteimage{{images/{im['file']}}}{{{tag}{self.inline(b['caption'] or im['alt'])}}}"
        if t == "callout":
            title = KIND[b["kind"]] + (": " + self.inline(b["title"]) if b["title"].strip() else "")
            return f"\\begin{{callout}}{{{title} {tag}}}\n{self.text(b['text'])}\n\\end{{callout}}"
        return self.quiz(b, tag)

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
        return f"\\begin{{selfcheck}}{{Check yourself {tag}}}\n{body}\n\\end{{selfcheck}}"

    def table(self, b, tag):
        # The leading {} in each row stops a cell such as "[0, 1]" being read as an option of the line break.
        rows = [r for r in [b["header"], *b["rows"]] if r]
        n = max(map(len, rows), default=0)
        if not n:
            return ""
        rows = [r + [""] * (n - len(r)) for r in rows]
        need = [min(max(max(len(r[i]) for r in rows), 6), 45) for i in range(n)]
        widths = [w / sum(need) for w in need]
        scale = min(1.0, sum(need) / 70)  # keep small tables narrow
        spec = "".join(rf">{{\raggedright\arraybackslash}}p{{\dimexpr {w * scale:.3f}\linewidth-2\tabcolsep\relax}}" for w in widths)
        line = lambda r, f="%s": "{}" + " & ".join(f % self.inline(c) for c in r) + r" \\"
        head = ""
        if b["header"]:
            head = line(rows.pop(0), "\\textbf{%s}") + "\n\\midrule\n\\endhead\n"
        cap = f"\n{{\\centering\\small {tag}{self.inline(b['caption'])}\\par}}\n" if b["caption"].strip() or tag else ""
        size = r"\scriptsize" if n > 8 else r"\footnotesize" if n > 5 else r"\normalsize"
        return cap + f"{{{size}\n\\begin{{longtable}}{{{spec}}}\n\\toprule\n{head}" + "\n".join(map(line, rows)) + "\n\\bottomrule\n\\end{longtable}}"

    def render(self):
        out = [PREAMBLE, rf"\title{{{self.inline(self.doc['title'])}}}", r"\author{}", r"\date{%s}" % ("Teacher edition" if self.edition == "teacher" else ""),
               r"\begin{document}", r"\maketitle", r"\tableofcontents", r"\medskip"]
        for s in self.doc["sections"]:
            out.append(rf"\section{{{self.inline(s['title'])}}}")
            if s["sources"]:
                out.append(rf"\sourceline{{{escape('; '.join(s['sources']), self.lost)}}}")
            out += [self.block(b) for b in s["blocks"]]
            for n in s["notes"]:
                body = "\n\n".join(escape(p, self.lost) for p in re.split(r"[\n\v]+", n["text"]) if p.strip())
                out.append(f"\\begin{{selfcheck}}{{Speaker notes (teacher only): {escape(n['label'], self.lost)}}}\n{body}\n\\end{{selfcheck}}")
        out += [r"\bigskip\begin{center}\small\textcolor{quiet}{Created by NRVL Apps}\end{center}", r"\end{document}"]
        return "\n\n".join(filter(None, out)) + "\n"
