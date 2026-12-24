"""Inline marks and math, shared by both renderers so the two outputs agree."""
import json
import re

from .extract import ExtractError, run_pandoc

_TOKEN = re.compile(r"`(?P<code>[^`\n]+)`|\\\((?P<math>.+?)\\\)|(?P<unclear>\[unclear(?::[^\]]*)?\])"
                    r"|\*\*(?P<bold>.+?)\*\*|(?<![\w*])\*(?=[^\s*])(?P<italic>[^*\n]+?)(?<=\S)\*(?![\w*])", re.S)


def one_form(text):
    r"""Some models write \[ ... \] inside a sentence. Read it as \( ... \), but leave code alone."""
    return re.sub(r"(`[^`\n]+`)|\\\[(.+?)\\\]", lambda m: m[1] or rf"\({m[2].strip()}\)", text, flags=re.S)


def parse(text):
    """Return [(kind, value)]; bold, italic and unclear hold a nested list."""
    text = one_form(text)
    out, pos = [], 0
    for m in _TOKEN.finditer(text):
        if m.start() > pos:
            out.append(("text", text[pos:m.start()]))
        kind = m.lastgroup
        if kind == "unclear":
            out.append((kind, [("text", "["), *parse(m[kind][1:-1]), ("text", "]")]))
        else:
            out.append((kind, parse(m[kind]) if kind in ("bold", "italic") else m[kind]))
        pos = m.end()
    if pos < len(text):
        out.append(("text", text[pos:]))
    return out


def pieces(text):
    """Split into ("p", text), ("ul", items) and (first number, items). Inside a box, the AI can only write a list as plain lines."""
    out, last = [], 0
    text = re.sub(r"\n(?=\s*\([a-z]\)\s)", "\n\n", text)  # each sub-part (a), (b) starts a new paragraph
    for line in text.strip().split("\n"):
        m = re.match(r"\s*(?:[-*•]|(\d+)[.)])\s+(\S.*)", line)
        kind = "p" if not m else "ol" if m[1] else "ul"
        if kind == "ol":
            if int(m[1]) in (1, last + 1):  # it may go on after a few bullets
                last = int(m[1])
            else:
                kind = "p"  # does not count 1, 2, 3
        if not line.strip():
            out.append(("gap", []))
        elif out and out[-1][0] == kind:
            out[-1][1].append((line, m and m[2]))
        elif kind != "p" and len(out) > 1 and out[-1][0] == "gap" and out[-2][0] == kind:  # blank lines between items
            out.pop()
            out[-1][1].append((line, m[2]))
        else:
            out.append((kind, [(line, m and m[2])]))
    # One marked line alone is a sentence, such as "2020. A good year".
    return [("p", "\n".join(a for a, _ in v)) if k == "p" or len(v) < 2 else (int(re.match(r"\s*(\d+)", v[0][0])[1]) if k == "ol" else k, [b for _, b in v]) for k, v in out if v]


# Commands that both pdfLaTeX (amsmath, amssymb) and Pandoc understand. Anything else is shown as marked source text.
_COMMANDS = set("""
alpha beta gamma delta epsilon varepsilon zeta eta theta vartheta iota kappa lambda mu nu xi pi varpi rho varrho sigma
varsigma tau upsilon phi varphi chi psi omega Gamma Delta Theta Lambda Xi Pi Sigma Upsilon Phi Psi Omega
frac dfrac tfrac binom sqrt sum prod coprod int iint iiint oint lim limsup liminf max min sup inf arg det dim exp ker ln log
gcd deg hom Pr sin cos tan cot sec csc arcsin arccos arctan sinh cosh tanh coth operatorname
hat widehat bar overline underline tilde widetilde vec dot ddot check breve acute grave mathring overbrace underbrace
overrightarrow overleftarrow overset underset stackrel boxed phantom substack
mathbb mathbf mathrm mathit mathcal mathfrak mathsf mathtt boldsymbol text textbf textit textrm mathop mathbin mathrel
left right middle big Big bigg Bigg bigl bigr Bigl Bigr biggl biggr Biggl Biggr langle rangle lfloor rfloor lceil rceil lvert
rvert lVert rVert vert Vert mid nmid parallel perp
cdot cdots ldots dots vdots ddots dotsc dotsb times div pm mp ast star circ bullet oplus ominus otimes odot cup cap bigcup
bigcap sqcup sqcap vee wedge bigvee bigwedge setminus
leq geq le ge neq ne lt gt ll gg approx equiv cong sim simeq propto prec succ preceq succeq doteq triangleq asymp
in notin ni subset supset subseteq supseteq subsetneq supsetneq emptyset varnothing
to rightarrow leftarrow leftrightarrow Rightarrow Leftarrow Leftrightarrow implies impliedby iff mapsto longrightarrow
longleftarrow Longrightarrow Longleftrightarrow longmapsto uparrow downarrow updownarrow hookrightarrow gets
nearrow searrow rightharpoonup rightleftharpoons
forall exists nexists neg lnot land lor top bot therefore because infty partial nabla ell hbar Re Im wp aleph prime angle
triangle square blacksquare checkmark dagger
quad qquad limits nolimits displaystyle textstyle scriptstyle bmod pmod mod not begin end hline
""".split())
_ENVS = {"aligned", "gathered", "split", "cases", "matrix", "pmatrix", "bmatrix", "vmatrix", "Vmatrix", "Bmatrix", "smallmatrix", "array"}


def clean_math(tex):
    """Return LaTeX that is safe to place in either output, or None when it cannot be trusted to compile."""
    from .render_latex import math_chars
    tex = tex.strip()
    for a, b in (("$$", "$$"), (r"\[", r"\]"), (r"\(", r"\)"), ("$", "$")):
        if tex.startswith(a) and tex.endswith(b) and len(tex) > len(a) + len(b):
            tex = tex[len(a):-len(b)].strip()
            break
    tex = re.sub(r"\\(begin|end)\{(?:align|eqnarray|flalign)\*?\}", r"\\\1{aligned}", tex)
    tex = re.sub(r"\\(begin|end)\{(?:gather|multline)\*?\}", r"\\\1{gathered}", tex)
    tex = re.sub(r"\\(begin|end)\{equation\*?\}|\\(?:label|tag\*?)\{[^{}]*\}|\\(?:nonumber|notag)\b", "", tex)
    tex = re.sub(r"\\xrightarrow(?:\[[^\]]*\])?\{((?:[^{}]|\{[^{}]*\})*)\}", r"\\overset{\1}{\\longrightarrow}", tex)  # Pandoc cannot draw this arrow
    tex = re.sub(r"\n\s*\n", "\n", tex).strip()
    # An underscore inside \text{...} is a letter there, not a subscript.
    tex = re.sub(r"(\\(?:text|textbf|textit|textrm)\{)([^{}]*)\}", lambda m: m[1] + re.sub(r"(?<!\\)([_&#%^])", lambda c: {"^": r"\textasciicircum "}.get(c[1], "\\" + c[1]), m[2]) + "}", tex)
    tex = math_chars(tex)
    if not tex:
        return None
    probe = tex.replace(r"\textasciicircum ", "")
    if set(re.findall(r"\\([A-Za-z]+)", probe)) - _COMMANDS or re.search(r"(?<!\\)[$#%]", probe) or not probe.isascii():
        return None
    names = re.findall(r"\\(?:begin|end)\{([^}]*)\}", probe)
    if set(names) - _ENVS:
        return None
    stack = []
    for m in re.finditer(r"\\\\|\\[{}]|\\(begin|end)\{(\w+)\}|\\(left|right)\b|[{}]", probe):
        t = m[0]
        if t in ("{",) or m[1] == "begin" or m[3] == "left":
            stack.append(m[2] or t)
        elif t == "}" or m[1] == "end" or m[3] == "right":
            want = {"}": "{", r"\right": r"\left"}.get(t, m[2])
            if not stack or stack.pop() != want:
                return None
    if stack:
        return None
    if not names and (r"\\" in probe or re.search(r"(?<!\\)&", probe)):
        tex = r"\begin{aligned}" + tex + r"\end{aligned}"
    return tex


class MathBank:
    """Check every formula once and hold its MathML. get() returns (latex, mathml), or None if unusable."""

    def __init__(self, doc):
        wanted = {}
        for s in doc["sections"]:
            self._walk(s["title"], wanted)
            for b in s["blocks"]:
                if b["type"] == "equation":
                    wanted[(b["latex"], True)] = None
                elif b["type"] != "code":
                    self._walk(b, wanted)
        self._walk(doc["title"], wanted)
        self.items = {}
        keys = [(k, clean_math(k[0])) for k in wanted]
        keys = [(k, tex) for k, tex in keys if tex]
        for (k, tex), html in zip(keys, _mathml([(tex, k[1]) for k, tex in keys])):
            if html:
                self.items[k] = (tex, html)
        self.rejected = [k[0] for k in wanted if k not in self.items]

    def _walk(self, value, wanted):
        if isinstance(value, str):
            for kind, v in parse(value):
                if kind == "math":
                    wanted[(v, False)] = None
                elif isinstance(v, list):
                    for m in re.findall(r"\\\((.+?)\\\)", one_form(value), re.S):
                        wanted[(m, False)] = None
        elif isinstance(value, list):
            for v in value:
                self._walk(v, wanted)
        elif isinstance(value, dict):
            for k, v in value.items():
                if k == "latex":
                    if v.strip():
                        wanted[(v, True)] = None
                else:
                    self._walk(v, wanted)

    def get(self, tex, display=False):
        return self.items.get((tex, display))


def _mathml(formulas):
    if not formulas:
        return []
    version = json.loads(run_pandoc(["-f", "markdown", "-t", "json"], input="x").stdout)["pandoc-api-version"]
    blocks = [{"t": "Div", "c": [[f"m{i}", [], []], [{"t": "Plain", "c": [
        {"t": "Math", "c": [{"t": "DisplayMath" if d else "InlineMath"}, tex]}]}]]} for i, (tex, d) in enumerate(formulas)]
    res = run_pandoc(["-f", "json", "-t", "html", "--mathml", "--wrap=none"],
                     input=json.dumps({"pandoc-api-version": version, "meta": {}, "blocks": blocks}))
    if res.returncode:
        raise ExtractError("Pandoc could not prepare the equations: " + res.stderr.strip()[-200:])
    found = dict(re.findall(r'<div id="m(\d+)">\s*(.*?)\s*</div>', res.stdout, re.S))
    return [found.get(str(i)) if "<math" in found.get(str(i), "") else None for i in range(len(formulas))]
