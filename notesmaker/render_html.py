"""Shared notes document -> one self-contained HTML file."""
import base64
import json
import re
from html import escape
from pathlib import Path

from .animate import W, scene, steps as stages
from .brand import LOGO
from .explore import points, tree
from .generate import ANIMATE, CALLOUTS, EXPLORE, GLOSSARY, QUIZ, WORKED, box_title, new_page, reading_guide, right_option
from .inline import parse, pieces
from .pictures import DECLARATION, TITLE, credits

TEMPLATE = Path(__file__).parent / "web" / "notes.html"


class HtmlRenderer:
    def __init__(self, doc, bank, edition, image_dir):
        self.doc, self.bank, self.edition, self.image_dir = doc, bank, edition, Path(image_dir)

    def tokens(self, tokens):
        out = []
        for kind, v in tokens:
            if kind == "text":
                out.append(escape(v))
            elif kind == "code":
                out.append(f"<code>{escape(v)}</code>")
            elif kind == "math":
                good = self.bank.get(v)
                # A formula cannot wrap, so a long one scrolls inside its line on a phone.
                out.append((f'<span class="long">{good[1]}</span>' if len(v) > 30 else good[1]) if good else f'<code>{escape(v)}</code> <span class="unclear">[unclear]</span>')
            elif kind == "unclear":
                out.append(f'<span class="unclear">{self.tokens(v)}</span>')
            else:
                tag = "strong" if kind == "bold" else "em"
                out.append(f"<{tag}>{self.tokens(v)}</{tag}>")
        return "".join(out)

    def inline(self, text):
        return self.tokens(parse(text))

    def paras(self, text, tag=""):
        out = []
        for i, (kind, v) in enumerate(pieces(text)):
            lead = tag if i == 0 else ""
            if kind == "p":
                out.append(f"<p>{lead}{self.inline(v)}</p>")
            else:
                out.append((f"<p>{lead}</p>" if lead else "") + ("<ul>" if kind == "ul" else f'<ol start="{kind}">') + "".join(f"<li>{self.inline(x)}</li>" for x in v) + ("</ul>" if kind == "ul" else "</ol>"))
        return "".join(out)

    @staticmethod
    def code(text, language=""):
        return (f'<figure class="code"><figcaption><span>{escape(language) or "code"}</span><button type="button" class="copy">Copy</button></figcaption>'
                f'<pre tabindex="0"><code>{escape(text.strip(chr(10)))}</code></pre></figure>')

    def display(self, tex, tag=""):
        good = self.bank.get(tex, True)
        if good:
            return f'<div class="eq scroll" tabindex="0" role="region" aria-label="Equation">{tag}{good[1]}</div>'
        return f'<p>{tag}<span class="unclear">[unclear equation]</span></p>' + self.code(tex, "LaTeX")

    def block(self, b):
        t = b["type"]
        tag = '<span class="added">Added</span> ' if b["origin"] != "source" else ""
        if t == "blank":
            return '<aside class="quiz"><p class="label">Your answer</p><p class="blank tall"></p></aside>'
        if t == "worked":
            steps = "".join(f"<li>{self.paras(s['text'])}{self.display(s['latex']) if s['latex'].strip() else ''}</li>" for s in b["steps"])
            check = self.paras(b["check"], "<strong>Check:</strong> ") if b["check"].strip() else ""
            return (f'<aside class="callout worked"><p class="label">{WORKED}: {self.inline(box_title(b))} {tag}</p>{self.paras(b["problem"])}'
                    f'<ol class="steps">{steps}</ol>{self.paras(b["answer"], "<strong>Answer:</strong> ")}{check}</aside>')
        if t == "flow":
            steps = "".join(f"<li><strong>{i}. {self.inline(s['label'])}</strong>{'<p>' + self.inline(s['detail']) + '</p>' if s['detail'].strip() else ''}</li>" for i, s in enumerate(b["steps"], 1))
            return f'<figure><p class="label">{self.inline(b["title"])} {tag}</p><ol class="flow">{steps}</ol></figure>'
        if t == "bars":
            top = max(b["values"])
            rows = "".join(f'<dt>{self.inline(n)}</dt><dd><span style="width:{70 * v / top:.1f}%"></span>{v:g}</dd>' for n, v in zip(b["labels"], b["values"]))
            return f'<figure><p class="label">{self.inline(b["title"])} {tag}</p><dl class="bars">{rows}</dl></figure>'
        if t == "paragraph":
            return self.paras(b["text"], tag)
        if t == "subheading":
            return f"<h3{' class=fresh' if new_page(b) else ''}>{self.inline(b['text'])}</h3>"
        if t == "list":
            el = "ol" if b["ordered"] else "ul"
            return (f"<p>{tag}</p>" if tag else "") + f"<{el}>" + "".join(f"<li>{self.inline(i)}</li>" for i in b["items"]) + f"</{el}>"
        if t == "code":
            return (f"<p>{tag}</p>" if tag else "") + self.code(b["text"], b["language"])
        if t == "table":
            cap = f"<caption>{tag}{self.inline(b['caption'])}</caption>" if tag or b["caption"].strip() else ""
            head = "<thead><tr>" + "".join(f'<th scope="col">{self.inline(c)}</th>' for c in b["header"]) + "</tr></thead>" if b["header"] else ""
            body = "".join("<tr>" + "".join(f"<td>{self.inline(c)}</td>" for c in r) + "</tr>" for r in b["rows"])
            return f'<div class="scroll" tabindex="0" role="region" aria-label="Table"><table>{cap}{head}<tbody>{body}</tbody></table></div>'
        if t == "explore":
            data = {"tree": tree(b["expression"], [i["symbol"] for i in b["inputs"]]), "inputs": [{**i, "name": self.inline(i["name"])} for i in b["inputs"]], "result": self.inline(b["result"])}  # names as safe HTML, with their math
            rows = "".join(f"<tr><td>{x:g}</td><td>{y:.4g}</td></tr>" for x, y in points(b))  # for print, and without JavaScript
            return (f'<aside class="quiz explore" data-explore="{escape(json.dumps(data))}"><p class="label">{EXPLORE}: {self.inline(b["title"])} {tag}</p>'
                    f'{self.display(b["latex"]) if b["latex"].strip() else ""}<table class="static"><thead><tr><th scope="col">{self.inline(b["inputs"][0]["name"])}</th>'
                    f'<th scope="col">{self.inline(b["result"])}</th></tr></thead><tbody>{rows}</tbody></table>{self.paras(b["notice"])}</aside>')
        if t == "animate":
            s = scene(b)
            data = {"width": W, "height": s.height, "items": s.items, "frames": [{**f, "say": self.inline(f["say"])} for f in s.frames]}
            told = "".join(f"<li>{self.inline(x)}</li>" for x in stages(b))  # for print, and without JavaScript
            return (f'<aside class="quiz motion" data-scene="{escape(json.dumps(data, separators=(",", ":")))}"><p class="label">{ANIMATE}: {self.inline(b["title"])} {tag}</p>'
                    f'<ol class="static">{told}</ol>{self.paras(b["notice"])}</aside>')
        if t == "equation":
            return self.display(b["latex"], tag)
        if t == "image":
            im = self.doc["images"][b["image_id"]]
            path = self.image_dir / im["file"]
            cap = self.inline(b["caption"] or im["alt"])
            if "figure" in im:  # a free image from the web: only its number and address, the rest is on the last page
                tag, cap = "", f'Figure {im["figure"]}: {self.link(im["credit"]["url"])}'
            if not path.is_file():
                return f'<figure class="missing">Image not found: {escape(im["file"])}<figcaption>{tag}{cap}</figcaption></figure>'
            mime = "jpeg" if path.suffix == ".jpg" else "png"
            data = base64.b64encode(path.read_bytes()).decode()
            return f'<figure><img alt="{escape(im["alt"])}" src="data:image/{mime};base64,{data}"><figcaption>{tag}{cap}</figcaption></figure>'
        if t == "callout":
            title = CALLOUTS[b["kind"]][0] + (": " + self.inline(box_title(b)) if box_title(b) else "")
            return f'<aside class="callout {b["kind"]}"><p class="label">{title} {tag}</p>{self.paras(b["text"])}</aside>'
        options = "<ol class='options'>" + "".join(f"<li>{self.inline(o)}</li>" for o in b["options"]) + "</ol>" if b["options"] else ""
        if b["answer"] is None:
            answer = '<p class="blank">Your answer:</p>'
        else:
            right = right_option(b)
            answer = f'<details class="answer"><summary>Show answer</summary><p><strong>{self.inline(b["answer"])}</strong></p>{self.paras(b["explanation"])}</details>'
        pick = "" if b["answer"] is None or right is None else f' data-right="{right}"'
        return f'<aside class="quiz"{pick}><p class="label">{QUIZ} {tag}</p>{self.paras(b["question"])}{options}{answer}</aside>'

    @staticmethod
    def link(url):
        return f'<a href="{escape(url)}" target="_blank" rel="noopener">{escape(url)}</a>'

    def brand(self):
        b, path = self.doc.get("brand") or {}, self.image_dir / LOGO
        lines = [f"<strong>{escape(b['college'])}</strong>" if b.get("college") else "", escape(" · ".join(filter(None, [b.get("course"), b.get("teacher")])))]
        text = "<br>".join(filter(None, lines))
        data = base64.b64encode(path.read_bytes()).decode() if path.is_file() else ""
        img = f'<img alt="Logo" src="data:image/png;base64,{data}">' if data else ""
        return f'<div class="brand">{img}<p>{text}</p></div>\n' if img or text else ""

    def render(self):
        toc, body = [], []
        for n, s in enumerate(self.doc["sections"], 1):
            title = self.inline(s["title"])
            toc.append(f'<li><a href="#s{n}">{title}</a></li>')
            src = f'<p class="source">Source: {escape("; ".join(s["sources"]))}</p>' if s["sources"] else ""
            notes = "".join(f'<aside class="speaker"><p class="label">Speaker notes (teacher only): {escape(x["label"])}</p>'
                            + "".join(f"<p>{escape(p)}</p>" for p in re.split(r"[\n\v]+", x["text"]) if p.strip()) + "</aside>" for x in s["notes"])
            body.append(f'<section id="s{n}"{" data-words" if s["title"] == GLOSSARY else ""}><details open><summary><h2><span class="num">{n}</span>{title}</h2></summary>{src}'
                        + "\n".join(map(self.block, s["blocks"])) + notes + "</details></section>")
        listed = credits(self.doc)
        if listed:
            n = len(body) + 1
            toc.append(f'<li><a href="#s{n}">{TITLE}</a></li>')
            rows = "".join(f'<li><strong>Figure {f}.</strong> “{escape(c["title"])}” by {escape(c["creator"])}. {escape(c["licence"])}, checked on {escape(c["date"])}. {self.link(c["url"])}</li>' for f, c in listed)
            body.append(f'<section id="s{n}"><details open><summary><h2><span class="num">{n}</span>{TITLE}</h2></summary><ul class="credits">{rows}</ul><p>{DECLARATION}</p></details></section>')
        guide = "; ".join(f'<strong class="{k} kind">{label}</strong> is {what}' for k, label, what in reading_guide(self.doc))
        if guide:
            guide = f'<p class="guide"><strong>Colour key.</strong> {guide}. <span class="added">Added</span> marks anything that is not in the source.</p>'
        plain = re.sub(r"\\\(|\\\)|\*\*|`", "", self.doc["title"])
        values = {"TITLE_TEXT": escape(plain), "TITLE": self.inline(self.doc["title"]), "TOC": "".join(toc), "BODY": "\n".join(body),
                  "GUIDE": guide, "BRAND": self.brand(),
                  "EDITION": "Teacher edition" if self.edition == "teacher" else "Student edition"}
        return re.sub(r"%%(\w+)%%", lambda m: values[m[1]], TEMPLATE.read_text("utf-8"))
