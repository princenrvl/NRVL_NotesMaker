import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
from notesmaker import animate, brand, explore, extract as ex, extras, generate as gen, pipeline, render_latex, tools, update
from notesmaker.inline import MathBank, clean_math, pieces
from notesmaker.render_html import HtmlRenderer
from notesmaker.render_latex import escape, escape_code

SAMPLES = Path(__file__).parent.parent / "samples"
NASTY = "50% of $5 & #1_a {x} ~ ^ \\input{/etc/passwd} <<a>> --flag naïve Łódź α ≤ 5 x² “q” — … € 中 😀 ─ │ ﬁ \u200b"


def read(name, tmp_path, key="f1"):
    return ex.extract(SAMPLES / name, key, tmp_path / "images")


# ---------- extraction ----------

@pytest.mark.parametrize("name,needles", [
    ("kmeans.pptx", ["# K-Means", "  - Each point", "| A | 1.0 | 1 |", "[[IMAGE f1img1: Bell", r"\sum_{i = 1}^{n}"]),
    ("regression.docx", ["# Linear Regression", r"\frac{1}{n}", "58", "model.fit", "[[IMAGE f1img1"]),
    ("regression.pdf", ["## Linear Regression", "2 58 60", "model.fit", "[[IMAGE f1img1"]),
    ("regression.md", ["# Linear Regression", r"\frac{1}{n}", "| 2 ", "R²"]),
    ("sampling.txt", ["SAMPLING BASICS", r"C:\data\orders_2025.csv"]),
])
def test_extracts_samples(name, needles, tmp_path):
    src = read(name, tmp_path)
    text = "\n".join(u["text"] for u in src.units)
    for n in needles:
        assert n in text
    for im in src.images.values():
        assert (tmp_path / "images" / im["file"]).stat().st_size > 0


def test_speaker_notes_are_separate(tmp_path):
    src = read("kmeans.pptx", tmp_path)
    assert "PRIVATE-REMARK" in src.units[0]["notes"]
    assert "PRIVATE-REMARK" not in "".join(u["text"] for u in src.units)


def test_other_formats(tmp_path):
    files = {
        "a.csv": ("x;y\n1;2\n" + "3;4\n" * 300, "| 1 | 2 |"), "b.html": ("<h1>T</h1><script>bad()</script><p>Hi <b>all</b></p>", "# T"),
        "c.rtf": (r"{\rtf1\ansi Hello \b bold\b0 text}", "Hello"), "d.py": ("def f():\n    return 1\n", "~~~~python"), "e.weird": ("just text", "just text"),
        "f.ipynb": (json.dumps({"nbformat": 4, "nbformat_minor": 5, "metadata": {}, "cells": [
            {"cell_type": "markdown", "id": "a", "metadata": {}, "source": "# Title"},
            {"cell_type": "code", "id": "b", "metadata": {}, "source": "print(6*7)", "execution_count": 1,
             "outputs": [{"output_type": "stream", "name": "stdout", "text": "42\n"}]}]}), "42"),
    }
    for name, (text, want) in files.items():
        p = tmp_path / name
        p.write_text(text)
        src = ex.extract(p, "f1", tmp_path)
        joined = "".join(u["text"] for u in src.units)
        assert want in joined and "bad()" not in joined
    assert "200 of 301" in ex.extract(tmp_path / "a.csv", "f1", tmp_path).warnings[0]


@pytest.mark.skipif(tools.WINDOWS and not tools.find("soffice"), reason="Windows needs LibreOffice for this")
def test_old_doc_converts(tmp_path):
    src = ex.extract(Path(__file__).parent / "old.doc", "f1", tmp_path)
    text = src.units[0]["text"]
    assert "Linear Regression" in text and "| 58" in text and "DOC" in src.warnings[0]


def test_bad_files_give_clear_messages(tmp_path, monkeypatch):
    from PIL import Image
    Image.new("RGB", (600, 800), "gray").save(tmp_path / "scan.pdf")
    monkeypatch.setattr(ex.ocr, "read", lambda paths: [""] * len(paths))
    cases = {"empty.txt": (b"", "empty"), "blank.md": (b"  \n", "blank"), "bin.xlsx": (b"PK\x03\x04\0\0\0\0", "not supported"),
             "locked.docx": (ex.OLE + b"\0" * 99, "password"), "bad.pptx": (b"nope", "damaged"), "bad.pdf": (b"%PDF-1.4 junk", "damaged"),
             "old.ppt": (ex.OLE + b"\0" * 99, "LibreOffice"), "bad.doc": (b"hello", "not a valid DOC"), "scan.pdf": (None, "scanned")}
    real = tools.find
    monkeypatch.setattr(tools, "find", lambda n: None if n == "soffice" else real(n))
    for name, (data, want) in cases.items():
        if data is not None:
            (tmp_path / name).write_bytes(data)
        with pytest.raises(ex.ExtractError, match=want):
            ex.extract(tmp_path / name, "f1", tmp_path)


def test_encrypted_pdf(tmp_path):
    with pytest.raises(ex.ExtractError, match="password-protected"):
        ex.extract(Path(__file__).parent / "locked.pdf", "f1", tmp_path)


def test_html_cannot_read_local_files(tmp_path):
    secret = tmp_path / "secret.png"
    secret.write_bytes(b"x")
    p = tmp_path / "p.html"
    p.write_text(f"<p>Hi there</p><img src='{secret}'>")
    src = ex.extract(p, "f1", tmp_path / "im")
    assert not src.images and src.warnings


# ---------- escaping and math ----------

def test_latex_escaping():
    assert escape("50% & $5 #1 a_b {x}") == r"50\% \& \$5 \#1 a\_b \{x\}"
    assert escape("\\input{x}") == r"\textbackslash{}input\{x\}"
    assert escape("~^") == r"\textasciitilde{}\textasciicircum{}"
    assert escape("--x") == "-{}-x"
    lost = set()
    assert escape("α²中", lost) == r"\ensuremath{\alpha}\textsuperscript{2}[U+4E2D]" and lost == {"中"}
    assert escape_code("a\\b{c}%") == r"a\textbackslash{}b\{c\}%"


def test_math_is_checked():
    assert clean_math(r"\frac{α}{2}") == r"\frac{\alpha }{2}"
    assert clean_math(r"a &= b \\ c &= d").startswith(r"\begin{aligned}")
    assert clean_math(r"\text{learning_rate}") == r"\text{learning\_rate}"
    for bad in (r"\input{x}", r"\def\a{b}", r"\write18{ls}", r"\frac{a}{b", "a % b", r"\left( x", r"\begin{tikzpicture}\end{tikzpicture}", ""):
        assert clean_math(bad) is None, bad


# ---------- conversion with a stand-in for the AI ----------

def blocks(uid, img):
    B = lambda t, **k: {"type": t, "origin": "source", **k}
    return [
        B("paragraph", text=NASTY + r" **bold \(x^2\)** *it* `a_b--c` \(\alpha\) [unclear: smudge] \(\badmacro\)"),
        B("subheading", text="Sub & more"), B("list", ordered=True, items=["[a] one", "two"]), B("code", language="python", text=NASTY + "\n\\end{Verbatim}\n\tx = {1}"),
        B("table", caption="T_1", header=["a", "b"], rows=[["[0, 1]", NASTY], ["*x"]]), B("equation", latex=r"\hat{y} = \sum_{i=1}^n w_i x_i"),
        B("equation", latex=r"\input{/etc/passwd}"), B("callout", kind="caution", title="Mind & gap", text="Careful"),
        B("callout", kind="analogy", title="", text="Like a map"), {**B("callout", kind="takeaway", title="", text="KEPT-SOLUTION"), "origin": "answer"},
        {**B("worked", title="MSE & co", problem="Find it", steps=[{"text": r"Add \(x_1\)", "latex": r"\frac{4+4+1}{3}"}, {"text": "[b] Stop", "latex": ""}],
             answer="SOLUTION-3", check="SOLUTION-CHECK"), "origin": "answer"},
        B("worked", title="Lecture example", problem="Show", steps=[{"text": "One", "latex": r"\badmacro"}], answer="5 & 6", check=""),
        B("flow", title="Pipe_line", steps=[{"label": "In & out", "detail": "50%"}, {"label": "[x]", "detail": ""}]),
        B("bars", title="Scores", labels=["a_1", "[b]"], values=[3, 0]), B("bars", title="Loss", labels=["a"], values=[-2]),
        B("glossary", terms=[{"name": "MSE", "meaning": "error & size"}], symbols=[{"name": r"\(\hat{y}\)", "meaning": "prediction"}]),
        {**B("quiz", question="Q?", options=["yes", "no"], answer="SECRET-ANSWER", explanation="SECRET-WHY"), "origin": "added"},
    ] + ([B("image", image_id=img, caption="Curve")] if img else []) + [B("image", image_id="nope", caption="x")]


def fake_ai(skip_last=False):
    def call(provider, prompt, cancel, tick):
        import re
        units = dict(re.findall(r"=== UNIT (\w+) .*?===\n(.*?)(?=\n\n=== UNIT|\nSOURCE ENDS)", prompt, re.S))
        ids = list(units)
        assert "PRIVATE-REMARK" not in prompt
        tick(1)
        return {"title": "Test & notes_1", "sections": [{"title": f"Sec {i} & co", "source_ids": [i, "ghost"], "blocks": [{"type": "code", "origin": "source", "language": "", "text": units[i]}] + blocks(i, None)}
                                                        for i in (ids[:-1] if skip_last else ids)]}
    return call


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("b")
    src = ex.extract(SAMPLES / "kmeans.pptx", "f1", tmp / "images")
    return pipeline.convert([src], "both", "claude", tmp / "out", call=fake_ai(skip_last=True))


@pytest.mark.parametrize("output,want,absent", [("latex", ".tex", ".html"), ("html", ".html", ".tex"), ("both", ".tex", None)])
def test_output_selection(output, want, absent, tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "compile_pdf", lambda *a: (None, None))
    src = read("sampling.txt", tmp_path)
    out = Path(pipeline.convert([src], output, "claude", tmp_path / "out", call=fake_ai())["folder"])
    kinds = {p.suffix for p in out.iterdir()}
    assert want in kinds and (absent is None or absent not in kinds)
    assert output != "both" or ".html" in kinds
    with pytest.raises(KeyError):
        pipeline.convert([src], "word", "claude", tmp_path, call=fake_ai())


def test_editions_coverage_and_images(built):
    d = Path(built["folder"])
    for ext in ("tex", "html"):
        teacher, student = (d / f"notes-teacher.{ext}").read_text("utf-8"), (d / f"notes-student.{ext}").read_text("utf-8")
        assert "PRIVATE-REMARK" in teacher and "SECRET-ANSWER" in teacher and "Added" in teacher and "slide 1" in teacher
        assert "Created by NRVL Apps" in teacher and "Created by NRVL Apps" in student
        assert not any(s in student for s in ("PRIVATE-REMARK", "SECRET-ANSWER", "SECRET-WHY", "SOLUTION-3", "SOLUTION-CHECK", "KEPT-SOLUTION"))
        assert "Your answer" in student and "Lecture example" in student and "Like in real life" in student
        assert "SOLUTION-3" in teacher and teacher.count("Word and symbol bank") >= 1 and "error" in teacher
    assert built["coverage"]["unused"] == ["kmeans.pptx, slide 3"]
    html = (d / "notes-teacher.html").read_text("utf-8")
    assert "data:image/png;base64" in html and "<math" in html and "%%" not in html.split("<main")[1]
    assert "http://" not in html.replace("http://www.w3.org", "") and "https://" not in html
    with zipfile.ZipFile(d / "overleaf-student.zip") as z:
        assert set(z.namelist()) == {"notes-student.tex", "images/f1img1.png"}
    with zipfile.ZipFile(pipeline.zip_all(d)) as z:
        assert "notes.json" not in z.namelist() and "notes-student.html" in z.namelist()


@pytest.mark.skipif(not tools.find("pdflatex"), reason="no pdflatex")
def test_tex_compiles_alone_and_with_images(built, tmp_path):
    assert "teacher.pdf" in built["files"] and "student.pdf" in built["files"], built["warnings"]
    shutil.copy(Path(built["folder"], "notes-teacher.tex"), tmp_path)
    res = subprocess.run([tools.find("pdflatex"), "-interaction=nonstopmode", "-halt-on-error", "notes-teacher.tex"], cwd=tmp_path, capture_output=True)
    assert res.returncode == 0, res.stdout[-1500:]


def test_answer_checking():
    with pytest.raises(gen.GenerateError):
        gen.check_answer({"title": "x", "sections": [{"title": "a", "source_ids": [], "blocks": [{"type": "script"}]}]}, set(), {})
    _, secs = gen.check_answer({"title": "x", "sections": [{"title": "a", "source_ids": [], "blocks": [
        {"type": "equation", "origin": "source", "latex": "\frac{1}{2} \times 3"}]}]}, set(), {})
    assert secs[0]["blocks"][0]["latex"] == r"\frac{1}{2} \times 3"


def test_notes_of_a_skipped_slide_reach_only_the_teacher(tmp_path):
    src = read("kmeans.pptx", tmp_path)

    def ai(provider, prompt, cancel, tick):
        return {"title": "T", "sections": [{"title": "S", "source_ids": ["f1u2"], "blocks": [{"type": "paragraph", "origin": "source", "text": src.units[1]["text"] + src.units[0]["text"]}]}]}
    doc = gen.generate([src], "claude", call=ai)
    assert "PRIVATE-REMARK" in str(doc["sections"][-1]["notes"])
    student = gen.student_edition(doc)
    assert [s["title"] for s in student["sections"]] == ["S"] and "PRIVATE-REMARK" not in str(student)


def test_arithmetic_is_recomputed():
    from notesmaker.arithmetic import mistakes
    good = [r"\frac{1}{62}+\frac{1}{61}=0.016129+0.016393=0.032522", r"\frac{1120}{36}=31.11", r"\frac{1{,}120\text{ GB}}{36\text{ GB}}\approx31.1",
            r"\frac{400}{10000}=0.04=4\%", r"\frac{10{,}000-400}{10{,}000}\times100=96\%", r"35\times 10^{9}\text{ bytes}=35\text{ GB}",
            r"\hat{y}=wx+b=5(3)+10=25", r"0.33\times 300=100", r"\sqrt{2}\approx 1.41", r"2^3=8", r"9^{9^{9^{9}}}=1", r"\sigma(0)=0.5",
            "\\begin{aligned} a &= 2+2 \\\\ &= 4 \\end{aligned}", r"\frac{1}{0}=3", r"0.5 = 1/2"]
    for tex in good:
        assert mistakes(tex) == [], tex
    for tex in (r"\frac{1}{60+5}+\frac{1}{60+2}=\frac{1}{65}+\frac{1}{62}\approx0.031250", r"(4+4+1)/3=4.5", r"12\times 12 = 146"):
        assert len(mistakes(tex)) == 1, tex


def test_faults_are_sent_back_then_flagged(tmp_path):
    p = tmp_path / "exam.md"
    p.write_text("**Q1**\n\nCompute the average squared error for errors four, four and one.\n")
    src, prompts = ex.extract(p, "f1", tmp_path), []

    def ai(provider, prompt, cancel, tick):
        prompts.append(prompt)
        return {"title": "T", "sections": [{"title": "S", "source_ids": ["f1u1"], "blocks": [
            {"type": "paragraph", "origin": "source", "text": src.units[0]["text"]},
            {"type": "worked", "origin": "added", "title": "x", "problem": "y", "answer": "4", "check": "", "steps": [{"text": "Add", "latex": r"\frac{4+4+1}{3}=4.5"}]}]}]}
    doc = gen.generate([src], "claude", call=ai)
    assert len(prompts) == 2 and "Wrong arithmetic" in prompts[1] and 'origin "answer"' in prompts[1]
    assert len(doc["warnings"]) == 2 and "does not add up" in doc["sections"][0]["blocks"][1]["steps"][0]["text"]


def test_box_titles_and_math_inside_unclear():
    from notesmaker.inline import parse
    block = {"type": "callout", "origin": "added", "kind": "definition", "title": "Definition: K-means", "text": "x"}
    raw = {"title": "T", "sections": [{"title": "S", "source_ids": ["f1u1"], "blocks": [block, {**block, "kind": "caution", "title": "Common mistake"},
        {"type": "flow", "origin": "added", "title": "F", "steps": [{"label": "1. Request", "detail": ""}, {"label": "Step 2: Go", "detail": ""}, {"label": "3D scan", "detail": ""}]}]}]}
    sections = gen.check_answer(raw, {"f1u1"}, set())
    sections = next(x for x in sections if isinstance(x, list)) if isinstance(sections, tuple) else sections
    assert [b["title"] for b in sections[0]["blocks"][:2]] == ["K-means", ""]
    assert [s["label"] for s in sections[0]["blocks"][2]["steps"]] == ["Request", "Go", "3D scan"]
    assert parse(r"[unclear: no \( d_i \)]")[0] == ("unclear", [("text", "["), ("text", "unclear: no "), ("math", " d_i "), ("text", "]")])


def test_thin_answer_is_retried_and_reported(tmp_path):
    src = read("sampling.txt", tmp_path)
    full, prompts = src.units[0]["text"], []

    def ai(texts):
        def call(provider, prompt, cancel, tick):
            prompts.append(prompt)
            return {"title": "T", "sections": [{"title": "S", "source_ids": ["f1u1"], "blocks": [{"type": "paragraph", "origin": "source", "text": texts.pop(0)}]}]}
        return call
    good = gen.generate([src], "claude", call=ai(["Sampling.", full]))
    assert len(prompts) == 2 and "left out" in prompts[1] and good["coverage"]["partly"] == []
    third = " ".join(full.split()[:len(full.split()) // 3])
    bad = gen.generate([src], "claude", call=ai([third, "Nothing"]))
    assert bad["coverage"]["partly"] == [src.units[0]["label"]]
    assert "Partly used" in pipeline.coverage_text(bad["coverage"]) and bad["sections"][0]["blocks"][0]["text"] == third
    with pytest.raises(gen.GenerateError, match="almost nothing"):  # a placeholder answer must never look like finished notes
        gen.generate([src], "claude", call=ai(["Test paragraph", "Test paragraph"]))


def test_question_papers_are_split_by_question(tmp_path):
    p = tmp_path / "exam.md"
    p.write_text("**Exam**\n\n**Q1**\n\nExplain.\n\n**Q2A)** Compute 5.\n")
    assert [u["label"] for u in ex.extract(p, "f1", tmp_path).units] == ["exam.md, opening", "exam.md, Q1", "exam.md, Q2"]


def test_claude_ignores_gateway_settings(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("ANTHROPIC_MODEL", "auto")
    assert not {"ANTHROPIC_BASE_URL", "ANTHROPIC_MODEL"} & set(tools.child_env())


def test_long_input_is_split_and_kept():
    units = [{"id": "a", "label": "a", "text": "line\n" * 9000, "notes": ""}, {"id": "b", "label": "b", "text": "end", "notes": ""}]
    chunks = gen.make_chunks(units)
    assert len(chunks) > 3 and "".join(t for c in chunks for _, t in c) == "line\n" * 9000 + "end"


def test_cancel_stops_the_ai_process(monkeypatch):
    import threading, time
    monkeypatch.setattr(gen, "command", lambda *_: [sys.executable, "-c", "import time; time.sleep(60)"])
    stop = threading.Event()
    threading.Timer(0.5, stop.set).start()
    start = time.monotonic()
    with pytest.raises(gen.Cancelled):
        gen._call("claude", "x", stop, lambda s: None)
    assert time.monotonic() - start < 5


# ---------- local models and web APIs ----------

@pytest.fixture
def ai_server():
    """A small stand-in for Ollama, LM Studio and web APIs. `plan` holds (status, headers, body) for each answer."""
    import http.server
    import threading
    state = {"plan": [], "seen": [], "ollama": False, "gone": threading.Event()}

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def send(self, status, body, headers=()):
            self.send_response(status)
            for h in headers:
                self.send_header(*h)
            self.end_headers()
            self.wfile.write(body.encode())

        def do_GET(self):
            state["seen"].append((self.path, self.headers.get("Authorization"), None))
            if self.path == "/v1/models":
                return self.send(200, json.dumps({"data": [{"id": n} for n in ("phonon-40m", "small-chat", "text-embed", "big:120b-cloud")]}))
            self.send(200 if state["ollama"] and self.path == "/api/version" else 404, '{"version": "1"}' if state["ollama"] else "no")

        def do_POST(self):
            state["seen"].append((self.path, self.headers.get("Authorization"), json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            status, headers, body = state["plan"].pop(0)
            if body == "HANG":
                self.send(200, "")
                self.wfile.flush()
                self.connection.recv(1)
                return state["gone"].set()
            self.send(status, body, headers)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    state["base"] = f"http://127.0.0.1:{srv.server_port}/v1"
    yield state
    srv.shutdown()


def sse(text, reason="stop"):
    parts = [{"choices": [{"delta": {"content": text[i:i + 7]}}]} for i in range(0, len(text), 7)] + [{"choices": [{"delta": {}, "finish_reason": reason}]}]
    return ": hello\n\n" + "".join(f"data: {json.dumps(p)}\n\n" for p in parts) + "data: [DONE]\n\n"


def ask(state, key="", cancel=None):
    from notesmaker import web_ai
    return web_ai.writer(state["base"], "small-chat", key)("the web API", "PROMPT", cancel, lambda s: None)


def test_web_api_streams_and_falls_back(ai_server):
    ai_server["plan"] = [(400, (), '{"error": {"message": "response_format is not supported"}}')] * 2 + [(200, (), sse('<think>{no}</think>```json\n{"title": "é"}\n```'))]
    assert ask(ai_server, "sk-1") == {"title": "é"}
    posts = [s for s in ai_server["seen"] if s[2]]
    assert [p[2].get("response_format", {}).get("type") for p in posts] == ["json_schema", "json_schema", "json_object"]
    assert [p[2].get("reasoning_effort") for p in posts] == ["none", None, None]
    assert all(p[1] == "Bearer sk-1" for p in posts) and "JSON Schema" in posts[0][2]["messages"][0]["content"]


def test_web_api_errors_are_readable_and_hide_the_key(ai_server):
    ai_server["plan"] = [(401, (), '{"error": {"message": "bad key sk-SECRET"}}')]
    with pytest.raises(gen.GenerateError, match="did not accept the API key") as e:
        ask(ai_server, "sk-SECRET")
    assert "SECRET" not in str(e.value)
    ai_server["plan"] = [(200, (), sse('{"title": ', "length"))]
    with pytest.raises(gen.GenerateError, match="incomplete answer because it ran out of space"):
        ask(ai_server)
    ai_server["plan"] = [(429, (("Retry-After", "0"),), "{}")] * 3
    with pytest.raises(gen.GenerateError, match="limit was reached"):
        ask(ai_server)
    from notesmaker import web_ai
    with pytest.raises(gen.GenerateError, match="https"):
        web_ai.models("http://example.com/v1", "sk-1")
    with pytest.raises(gen.GenerateError, match="Could not reach"):
        web_ai.models("http://127.0.0.1:9/v1")


def test_ollama_gets_enough_context(ai_server):
    ai_server["ollama"] = True
    ai_server["plan"] = [(200, (), '{"message": {"content": "{\\"title\\""}}\n{"message": {"content": ": \\"T\\"}"}, "done": true, "done_reason": "stop"}\n')]
    assert ask(ai_server) == {"title": "T"}
    path, _, body = ai_server["seen"][-1]
    assert path == "/api/chat" and body["options"]["num_ctx"] >= 16000 and body["format"] == gen.SCHEMA


def test_cancel_stops_a_local_model(ai_server):
    import threading
    ai_server["plan"], cancel = [(200, (), "HANG")], threading.Event()
    threading.Timer(0.5, cancel.set).start()
    with pytest.raises(gen.Cancelled):
        ask(ai_server, cancel=cancel)
    assert ai_server["gone"].wait(3)


def test_local_models_are_found_and_stay_local(ai_server, monkeypatch):
    from notesmaker import web_ai
    monkeypatch.setattr(web_ai.tools, "find", lambda name: None)  # never start the real LM Studio
    monkeypatch.setattr(web_ai, "LOCAL", {"Ollama": ai_server["base"], "LM Studio": "http://127.0.0.1:9/v1"})
    assert [m["model"] for m in web_ai.local_models()] == ["small-chat"]
    assert "call" in pipeline.choose("local") and pipeline.choose("claude")["call"].func is gen._call
    with pytest.raises(gen.GenerateError, match="No local model"):
        pipeline.choose("local", "https://example.com/v1", "small-chat")


def test_lm_studio_server_is_started_only_when_nothing_answers(ai_server, monkeypatch, tmp_path):
    from notesmaker import web_ai
    log = tmp_path / "log"
    lms = fake_command(tmp_path, "lms", f"open({str(log)!r}, 'a').write(' '.join(sys.argv[1:]))")
    monkeypatch.setattr(web_ai.tools, "find", lambda name: lms)
    monkeypatch.setattr(web_ai, "LOCAL", {"LM Studio": ai_server["base"]})
    assert web_ai.local_models() and not log.exists()
    monkeypatch.setattr(web_ai, "LOCAL", {"LM Studio": "http://127.0.0.1:9/v1"})
    assert web_ai.local_models() == []
    assert log.read_text("utf-8") == "server start --port 9 --bind 127.0.0.1"


# ---------- study aids and branding ----------

def aids_doc():
    """A lesson and a graded question. SECRET marks what only the teacher may see."""
    q = lambda origin, answer, options=(): {"type": "quiz", "origin": origin, "question": 'Is \\( k \\) "chosen"?', "options": list(options), "answer": answer, "explanation": "Because."}
    box = lambda kind, title, text, origin="source": {"type": "callout", "origin": origin, "kind": kind, "title": title, "text": text}
    lesson = [box("definition", "", "A group of close points. More detail follows here."), {"type": "equation", "origin": "source", "latex": r"J = \frac{1}{n}"},
              box("caution", "Scale", "Forgetting to scale the data first, e.g. metres. It matters."), box("takeaway", "", "Scale first."),
              q("added", "B. Yes", ["No", "Yes"]), q("added", "Not listed", ["No", "Yes"]), q("source", "SECRET-graded")]
    solution = [box("definition", "Trick", "SECRET-definition", "answer"), {"type": "equation", "origin": "answer", "latex": "SECRET = 1"}, box("caution", "Marks", "SECRET-caution", "answer")]
    table = {"type": "table", "origin": "added", "caption": "", "header": ["Term", "Meaning"], "rows": [["#tag <b>", "50% & more"], ["Clusters", "Same as above"]]}
    sec = lambda title, blocks, notes=(): {"title": title, "sources": [], "blocks": blocks, "notes": list(notes)}
    return {"title": "Clusters: a \\( k \\) lesson", "images": {}, "warnings": [], "coverage": {"total": 1, "unused": [], "partly": [], "unused_images": []},
            "sections": [sec("Clusters", lesson, [{"label": "Slide 1", "text": "SECRET-note"}]), sec("Question 1", solution), sec(gen.GLOSSARY, [table])]}


@pytest.fixture(scope="module")
def aided(tmp_path_factory):
    from PIL import Image
    tmp = tmp_path_factory.mktemp("aids")
    old, brand.FOLDER = brand.FOLDER, tmp / "saved"
    try:
        Image.new("RGB", (2000, 500), "navy").save(tmp / "logo.jpg")
        with open(tmp / "logo.jpg", "rb") as fh:
            brand.save({"college": "Arts & Science <College>", "course": "DS_101", "teacher": "A. Teacher"}, fh)
        with pytest.raises(ValueError, match="PNG or JPG"):
            brand.save({}, io.BytesIO(b"<svg onload='x()'/>"))
        res = pipeline.build(aids_doc(), ("tex", "html"), tmp, tmp, brand=brand.load(), logo=brand.logo())
        yield res, Path(res["folder"])
    finally:
        brand.FOLDER = old


def test_student_files_never_hold_solutions(aided):
    res, folder = aided
    seen = 0
    for p in folder.rglob("*student*"):
        texts = [p.read_bytes()]
        if p.suffix == ".zip":
            with zipfile.ZipFile(p) as z:
                texts = [z.read(n) for n in z.namelist()]
        if p.suffix == ".pdf":
            import pypdfium2
            pdf = pypdfium2.PdfDocument(p)
            texts = ["".join(page.get_textpage().get_text_range() for page in pdf).encode()]
        assert not any(b"SECRET" in t for t in texts), p.name
        seen += 1
    assert seen >= 7
    assert "SECRET-graded" in (folder / "notes-teacher.html").read_text("utf-8")
    assert "Not listed" not in (folder / "notes-student.html").read_text("utf-8")  # quiz answers stay out of the student notes


def test_cards_and_quiz(aided):
    _, folder = aided
    lines = (folder / "flashcards-student.txt").read_text("utf-8").splitlines()
    cards = [x.split("\t") for x in lines if not x.startswith("#")]
    assert lines[:2] == ["#separator:tab", "#html:true"] and lines[2].startswith("#deck:Clusters: a k lesson")
    assert [len(c) for c in cards] == [2] * 4  # a definition, one new term, two quiz questions; "Clusters" is not repeated
    assert cards[1][0].startswith("&#35;tag &lt;b&gt;") and r"\(k\)" in cards[2][0] and '"' not in "".join(lines)
    deck = (folder / "flashcards-student.html").read_text("utf-8")
    assert deck.count('class="face front"') == deck.count('class="face back"') == 4 and "%%" not in deck and 'id="quiz"' not in deck
    page = (folder / "practice-student.html").read_text("utf-8")
    assert page.count("data-right=1") == 1 and page.count('<article class="quiz"') == 2 and "%%" not in page


def test_revision_sheet_is_one_page_when_full(tmp_path):
    doc = aids_doc()
    doc["sections"][0]["blocks"] += [{"type": "equation", "origin": "source", "latex": r"\begin{aligned}a_{%d} &= 1 \\ b &= \frac{2}{3} \\ c &= 4\end{aligned}" % i} for i in range(30)]
    doc["sections"][-1]["blocks"][0]["rows"] = [[f"Term {i}", "A meaning of average length for one term."] for i in range(200)]
    groups, left = extras.sheet(doc, MathBank(doc))
    assert left > 0 and groups[0][0] == "Formulas"
    res = pipeline.build(doc, ("tex",), tmp_path, tmp_path)
    assert not res["warnings"]
    if "sheet.pdf" in res["files"]:
        import pypdfium2
        assert len(pypdfium2.PdfDocument(Path(res["folder"], res["files"]["sheet.pdf"]))) == 1


def test_branding(aided):
    res, folder = aided
    assert not res["warnings"]
    page, tex = (folder / "notes-student.html").read_text("utf-8"), (folder / "notes-student.tex").read_text("utf-8")
    assert "Arts &amp; Science &lt;College&gt;" in page and 'alt="Logo"' in page and r"Arts \& Science" in tex and r"DS\_101" in tex
    with zipfile.ZipFile(folder / "overleaf-student.zip") as z:
        assert f"images/{brand.LOGO}" in z.namelist()
    from PIL import Image
    assert max(Image.open(folder / "images" / brand.LOGO).size) <= 900


def test_sentences_are_not_cut_inside_math():
    assert extras._short("The mean uses every single value. It moves.") == "The mean uses every single value."
    assert extras._short(r"Take the value \( a. B \) for all of it here") == r"Take the value \( a. B \) for all of it here"


def test_unmarked_solutions_are_hidden(tmp_path):
    p = tmp_path / "exam.md"
    p.write_text("**Exam**\n\n**Q1**\n\nExplain.\n\n**Q2**\n\nCompute 5.\n\n**Q3**\n\nName it.\n")
    units = ex.extract(p, "f1", tmp_path).units
    para = lambda origin, text: {"type": "paragraph", "origin": origin, "text": text}
    worked = {"type": "worked", "origin": "added", "title": "T", "problem": "SECRET", "steps": [], "answer": "SECRET", "check": ""}
    sec = lambda n, *blocks: {"title": f"Question {n}", "source_ids": [f"f1u{n + 1}"], "blocks": list(blocks)}
    note = {"type": "callout", "origin": "source", "kind": "note", "title": "", "text": "SECRET"}
    doc = gen.assemble("Exam", [sec(1, para("source", "Explain."), para("added", "SECRET model answer"), note),
                                sec(2, para("added", "The idea")), sec(2, para("source", "Compute 5."), worked, para("added", "SECRET again")),
                                sec(3, para("added", "The concept"), para("answer", "SECRET"), para("added", "SECRET summary"))], units, {})
    student = json.dumps(gen.student_edition(doc)["sections"])
    assert "SECRET" not in student and "Explain." in student and "Compute 5." in student and "The concept" in student
    text = " ".join(doc["warnings"])
    assert "solution to Q1" in text and "solution to Q3" not in text and "text of Q3 is missing" in text


def test_display_math_inside_a_sentence():
    from notesmaker.inline import parse
    assert ("math", "x^2") in parse(r"so \[ x^2 \] holds") and parse(r"`a\[1\]`") == [("code", r"a\[1\]")]


# ---------- editing ----------

def finished(tmp_path):
    src = read("kmeans.pptx", tmp_path)
    doc = gen.generate([src], "fake", call=fake_ai())
    return pipeline.build(doc, ("html",), tmp_path / "out", src.image_dir), src


def test_edits_reach_every_file_and_can_be_undone(tmp_path):
    res, _ = finished(tmp_path)
    folder = Path(res["folder"])
    (folder / "my own file.txt").write_text("keep")
    doc = pipeline.load_notes(folder)
    sections = [{"index": i, "title": s["title"], "blocks": s["blocks"]} for i, s in enumerate(doc["sections"])]
    gone = sections.pop(1)
    sections[0]["title"] = "EDITED-TITLE"
    sections[0]["blocks"].insert(0, {"type": "paragraph", "origin": "answer", "text": "HIDDEN-LINE"})
    new = pipeline.change(res, "save", {"title": "New name", "sections": sections})
    teacher, student = (folder / "notes-teacher.html").read_text("utf-8"), (folder / "notes-student.html").read_text("utf-8")
    assert new["folder"] == str(folder) and "EDITED-TITLE" in teacher and "EDITED-TITLE" in student and "New name" in student
    assert "HIDDEN-LINE" in teacher and "HIDDEN-LINE" not in student
    assert set(new["coverage"]["unused"]) >= set(doc["sections"][gone["index"]]["sources"]) - {x for s in pipeline.load_notes(folder)["sections"] for x in s["sources"]}
    back = pipeline.change(new, "undo", {})
    assert "EDITED-TITLE" not in (folder / "notes-teacher.html").read_text("utf-8") and back["title"] == doc["title"]
    assert (folder / "my own file.txt").read_text("utf-8") == "keep" and not list(folder.parent.glob(".new-*"))
    assert not any(n.endswith(".json") for n in zipfile.ZipFile(pipeline.zip_all(folder)).namelist())


def test_bad_edits_change_nothing(tmp_path):
    res, _ = finished(tmp_path)
    before = (Path(res["folder"]) / "notes-teacher.html").read_bytes()
    bad = [[], [{"index": 99, "title": "x", "blocks": []}], [{"index": 0, "title": "x", "blocks": [{"type": "script"}]}],
           [{"index": 0, "title": "x", "blocks": [{"type": "bars", "origin": "added", "title": "", "labels": ["a"], "values": [None]}]}]]
    for sections in bad:
        with pytest.raises(gen.GenerateError, match="could not be saved"):
            pipeline.change(res, "save", {"title": "x", "sections": sections})
    assert (Path(res["folder"]) / "notes-teacher.html").read_bytes() == before


def test_one_section_is_written_again(tmp_path):
    res, _ = finished(tmp_path)
    old = pipeline.load_notes(res["folder"])
    seen = []

    def again(provider, prompt, cancel, tick):
        seen.append(prompt)
        return {"title": "ignored", "sections": [{"title": "REWRITTEN", "source_ids": old["sections"][0]["source_ids"], "blocks": [
            {"type": "worked", "origin": "added", "title": "Sum", "problem": "Add.", "steps": [{"text": "Add", "latex": r"12 \times 12 = 146"}], "answer": "146", "check": ""}]}]}
    pipeline.change(res, "redo", {"index": 0, "request": "Make it SHORTER"}, call=again)
    new = pipeline.load_notes(res["folder"])
    assert "Make it SHORTER" in seen[0] and old["sections"][0]["title"] in seen[0] and "PRIVATE-REMARK" not in seen[0]
    assert new["sections"][0]["title"] == "REWRITTEN" and new["sections"][0]["notes"] == old["sections"][0]["notes"] and new["title"] == old["title"]
    assert new["sections"][1:] == old["sections"][1:]
    assert any("146" in w for w in new["warnings"])
    fixed = [{"index": i, "title": s["title"], "blocks": s["blocks"]} for i, s in enumerate(new["sections"])]
    fixed[0]["blocks"][0]["steps"][0]["latex"] = r"12 \times 12 = 144"
    pipeline.change(res, "save", {"title": "T", "sections": fixed})
    last = pipeline.load_notes(res["folder"])
    assert not any("146" in w for w in last["warnings"]) and "unclear" not in last["sections"][0]["blocks"][0]["steps"][0]["text"]


# ---------- question paper and notebook ----------

def question(**more):
    return {"topic": "Slide", "level": "easy", "marks": 5, "question": "Find \\( k \\) for 50% & more.\n(a) one [2]\n(b) two [3]", "code": "x = {1: 'a_b'}  # \\(", "table": {"header": ["Shop"], "rows": [["A & B"]]},
            "options": [], "answer": "SECRET answer", "points": [{"text": "SECRET step", "latex": r"12 \times 12 = 144", "marks": 5}], **more}


def answers(*replies):
    left, prompts = list(replies), []

    def call(provider, prompt, cancel, tick, schema):
        prompts.append(prompt)
        return left.pop(0)
    return call, prompts


def test_paper_is_checked_and_hides_its_answers(tmp_path):
    src = read("kmeans.pptx", tmp_path)
    res = pipeline.build(gen.generate([src], "fake", call=fake_ai()), ("tex", "html"), tmp_path / "out", src.image_dir)
    choice = question(marks=5, options=["(a) Yes", "(b) No"], answer="(b) No", points=[{"text": "SECRET", "latex": "", "marks": 5}])
    bad = {"questions": [question(), question(points=[{"text": "x", "latex": r"12 \times 12 = 146", "marks": 4}], options=["p", "q"])]}
    call, prompts = answers(bad, {"questions": [question(), choice]})
    ask = {"sections": [0], "marks": "10", "count": 2, "minutes": "", "level": "hard", "title": "Test_1 & more", "request": "No CALCULATORS"}
    new = pipeline.make_extra(res, "paper", ask, call=call)
    assert "No CALCULATORS" in prompts[0] and "PRIVATE-REMARK" not in prompts[0]
    for fault in ("adds up to 4", "exactly one of the options", "146"):
        assert fault in prompts[1]
    folder, files = Path(new["folder"]), new["files"]
    assert not [w for w in new["made"]["paper"] if "topic" not in w], new["made"]
    for ending in ("tex", "html"):
        student, teacher = ((folder / files[f"paper-{e}.{ending}"]).read_text("utf-8") for e in ("student", "teacher"))
        assert "SECRET" not in student and "Level:" not in student and "SECRET step" in teacher and "[5 marks]" in student and "(a) Yes" not in student
    if new["compiler"]:
        assert {"paper-student.pdf", "paper-teacher.pdf"} <= set(files)
    call, _ = answers(bad, bad)
    second = pipeline.make_extra(new, "paper", ask, call=call)
    assert second["files"]["paper-student.tex"] == "question-paper-2-student.tex" and (folder / files["paper-student.tex"]).is_file()
    assert any("adds up to 4" in w for w in second["made"]["paper"])
    sections = [{"index": i, "title": s["title"], "blocks": s["blocks"]} for i, s in enumerate(pipeline.load_notes(folder)["sections"])]
    saved = pipeline.change(second, "save", {"title": "T", "sections": sections})
    assert (folder / saved["files"]["paper-teacher.tex"]).is_file() and saved["made"] == second["made"]


def test_paper_settings_are_checked(tmp_path):
    res, _ = finished(tmp_path)
    good = {"sections": [0], "marks": 10, "count": 2}
    for change, message in (({"sections": []}, "at least one topic"), ({"sections": [99]}, "topics have changed"), ({"marks": "ten"}, "whole number"), ({"count": 11}, "more questions than marks"), ({"minutes": 0.2}, "The time")):
        with pytest.raises(gen.GenerateError, match=message):
            pipeline.make_extra(res, "paper", {**good, **change}, call=answers()[0])


def test_notebook_keeps_solutions_and_unsafe_code_out(tmp_path):
    res, _ = finished(tmp_path)
    task = {"title": "Mean of $5", "level": "easy", "task": "Set `m` to \\( \\bar{x} \\).", "starter": "m = None", "solution": "m = sum(data) / len(data)  # SECRET", "check": "assert m == 2, 'Divide by n'", "explanation": "SECRET why"}
    raw = {"setup": "import math\ndata = [1, 2, 3]", "tasks": [task, {**task, "solution": "import os\nm = 2"}, {**task, "solution": "m = = 2"}, {**task, "starter": task["solution"]}, {**task, "check": "open('x')"}]}
    call, prompts = answers(raw, raw)
    new = pipeline.make_extra(res, "notebook", {"sections": [0], "count": 5}, call=call)
    assert "uses os" in prompts[1] and "not valid Python" in prompts[1] and "shows its solution" in prompts[1] and "uses open" in prompts[1]
    assert any("1 usable tasks, not 5" in w for w in new["made"]["notebook"])
    student, teacher = (json.loads((Path(new["folder"]) / new["files"][f"notebook-{e}.ipynb"]).read_text("utf-8")) for e in ("student", "teacher"))
    assert "SECRET" not in json.dumps(student) and "SECRET why" in json.dumps(teacher)
    text = "\n".join(c["source"] for c in student["cells"] if c["cell_type"] == "markdown")
    assert r"$\bar{x}$" in text and r"Mean of \$5" in text
    exec("\n".join(c["source"] for c in teacher["cells"] if c["cell_type"] == "code"), {})
    with pytest.raises(gen.GenerateError, match="setup cell uses os"):
        pipeline.make_extra(res, "notebook", {"sections": [0], "count": 1}, call=answers(*[{**raw, "setup": "import os"}] * 2)[0])


def test_quit_in_the_mac_app_ends_cleanly(tmp_path):
    import os
    import urllib.request
    code = f"from pathlib import Path; from notesmaker import server; server.WORK = Path({str(tmp_path)!r}); server.main()"
    proc = subprocess.Popen([sys.executable, "-c", code], cwd=Path(gen.__file__).parent.parent, env={**os.environ, "NOTESMAKER_WINDOW": "1"},
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        url = proc.stdout.readline().strip()
        web = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())
        web.open(url, timeout=5).read()
        web.open(urllib.request.Request(url.split("/?")[0] + "/api/quit", data=b""), timeout=5).read()
        assert proc.wait(10) == 0, proc.stderr.read()  # the window is still open here, so stdin is too
    finally:
        proc.kill()


def test_lists_written_as_lines_inside_boxes():
    assert pieces("Steps:\n1. a\n2. b\n- x\n- y\n3. c\n4. d") == [("p", "Steps:"), (1, ["a", "b"]), ("ul", ["x", "y"]), (3, ["c", "d"])]
    assert pieces("1. a\n\n2. b") == [(1, ["a", "b"])]
    assert pieces("one\ntwo\n\nthree") == [("p", "one\ntwo"), ("p", "three")]
    assert pieces("2020. A good year\n- 5 degrees") == [("p", "2020. A good year"), ("p", "- 5 degrees")]


def test_box_names_and_new_pages():
    assert gen.box_title({"title": "Pipeline Intuition"}) == "Pipeline" and gen.box_title({"title": "Intuition"}) == "Intuition"
    fresh = lambda text: gen.new_page({"type": "subheading", "text": text})
    assert fresh("Question 2") and fresh("Q3: Trees") and not fresh("(a) Recall") and not fresh("Quality 1") and not fresh("Question 2 (b)")


def test_box_colours_are_readable():
    """White text on every colour of every title bar, at least 4.5:1."""
    def light(h):
        c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        return sum(w * (x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4) for w, x in zip((.2126, .7152, .0722), c))
    tex = dict(re.findall(r"\\definecolor\{(\w+)\}\{HTML\}\{(\w+)\}", render_latex.PREAMBLE))
    css = Path(render_latex.__file__).with_name("web").joinpath("notes.html").read_text("utf-8")
    for kind in [*gen.CALLOUTS, "worked"]:
        for name, var in ((kind, "a"), (kind + "2", "b")):
            assert 1.05 / (light(tex[name]) + .05) >= 4.5, name
            assert f"--{kind}-{var}:#{tex[name].lower()}" in css  # both outputs use the same colours


@pytest.mark.skipif(not tools.find("pdflatex"), reason="no pdflatex")
def test_tables_boxes_and_sections_on_pages(tmp_path):
    """compiles: a table that fits stays whole, a long one repeats its heading, and every section starts a page."""
    import pypdfium2
    table = lambda n, mark: {"type": "table", "origin": "source", "caption": mark, "header": ["HEAD" + mark, "B"], "rows": [[f"{mark}{i}x", "b"] for i in range(n)]}
    text = {"type": "paragraph", "origin": "source", "text": "Filler words. " * 330}
    box = {"type": "callout", "origin": "source", "kind": "note", "title": "BOXTOP", "text": "word " * 150 + "BOXEND"}
    sec = lambda title, *blocks: {"title": title, "sources": [], "blocks": list(blocks), "notes": []}
    doc = {"title": "Pages", "sections": [sec("One", text, table(15, "S")), sec("Two", table(70, "L")), sec("Three", text, box)], "images": {}, "units": [], "warnings": [],
           "coverage": {"total": 0, "unused": [], "partly": [], "unused_images": []}}
    r = pipeline.build(doc, ("tex",), tmp_path, tmp_path)
    pages = [p.get_textpage().get_text_range() for p in pypdfium2.PdfDocument(Path(r["folder"], r["files"]["teacher.pdf"]))]
    on = lambda word: [i for i, p in enumerate(pages) if word in p]
    assert on("HEADS") == on("S0x") == on("S14x") and len(on("S0x")) == 1
    assert len(on("HEADL")) == len({*on("L0x"), *on("L35x"), *on("L69x")}) >= 2
    assert on("BOXTOP") == on("BOXEND")
    assert all(pages[on(first)[0]].strip().startswith(("Pages", "Teacher")) for first in ("HEADL",)) and on("HEADL")[0] > on("S14x")[0]


# ---------- sliders, parallel parts, timing ----------

def slider_block(expression="1/(k + r)", **first):
    return {"type": "explore", "origin": "added", "title": "Rank score", "latex": r"s = \frac{1}{k + r}", "expression": expression, "result": "Score", "notice": "Move the rank.",
            "inputs": [{"symbol": "r", "name": "Rank", "min": 1, "max": 100, "step": 1, "start": 1, **first}, {"symbol": "k", "name": r"Constant \(k\)", "min": 10, "max": 90, "step": 5, "start": 50}]}


def test_slider_formulas_are_checked():
    assert explore.tree("-exp(k)*r^2", ["k", "r"]) == ["*", ["neg", ["exp", "k"]], ["^", "r", 2]]
    assert explore.checked(slider_block())["type"] == "explore" and explore.points(slider_block())[0] == (1, 1 / 51)
    for bad in ("__import__('os')", "k.r", "(lambda: 1)()", "k if r else 1", "'a'*9", "x + 1", "min(k)", "9**9**9**9", "log(0*r)", "1/(r - 1)", "(0 - k)**0.5", ""):
        assert explore.checked(slider_block(bad))["type"] == "equation", bad
    assert explore.checked(slider_block(step=0))["type"] == "equation" and explore.checked(slider_block(start=500))["type"] == "equation"
    assert explore.checked({**slider_block("bad("), "latex": ""}) is None


def test_slider_operations_match_the_page():
    page = Path(render_latex.__file__).with_name("web").joinpath("notes.html").read_text("utf-8")
    names = re.search(r"const ops = \{(.*?)\};", page, re.S)[1]
    assert set(re.findall(r"(?:'(.)'|(\w+)): (?:\(|a =>|Math)", names)) == {(o, "") if not o.isalnum() else ("", o) for o in explore.OPS}


def test_slider_block_compiles_and_is_hidden_when_it_is_an_answer(tmp_path):
    sec = {"title": "One", "sources": [], "blocks": [slider_block(), {**slider_block(), "origin": "answer", "title": "SECRETBLOCK"}], "notes": []}
    doc = {"title": "Sliders", "sections": [sec], "images": {}, "units": [], "warnings": [], "coverage": {"total": 0, "unused": [], "partly": [], "unused_images": []}}
    r = pipeline.build(doc, ("tex", "html"), tmp_path, tmp_path)
    assert not r["warnings"] and (not tools.find("pdflatex") or "teacher.pdf" in r["files"])
    page = lambda e: Path(r["folder"], f"notes-{e}.html").read_text("utf-8")
    assert "data-explore=" in page("student") and "SECRETBLOCK" in page("teacher") and "SECRETBLOCK" not in page("student")


def test_student_page_does_not_hold_the_right_option():
    b = {"type": "quiz", "origin": "added", "question": "Q", "options": ["one", "two"], "answer": "two", "explanation": ""}
    doc = {"title": "T", "images": {}, "sections": [{"title": "S", "sources": [], "notes": [], "blocks": [b]}], "coverage": None}
    render = lambda d, e: HtmlRenderer(d, MathBank(d), e, ".").render()
    assert 'data-right="1"' in render(doc, "teacher") and "data-right=" not in render(gen.student_edition(doc), "student")


def many_parts(tmp_path, n=5):
    (tmp_path / "long.md").write_text("\n\n".join(f"# Topic {i}\n\n" + f"Alpha{i} beta gamma delta. " * 250 for i in range(n)))
    return ex.extract(tmp_path / "long.md", "f1", tmp_path / "im")


def test_parts_run_together_in_order_and_finished_ones_are_reused(tmp_path):
    src, now, most, asked, broken = many_parts(tmp_path), [0], [0], [], [True]
    inner, guard = fake_ai(), threading.Lock()

    def call(provider, prompt, cancel, tick):
        with guard:
            now[0] += 1
            most[0] = max(most[0], now[0])
            asked.append(prompt)
        time.sleep(.15)
        now[0] -= 1
        if broken[0] and "=== UNIT f1u4 " in prompt:
            raise gen.GenerateError("limit reached")
        return inner(provider, prompt, cancel, tick)
    total, written = len(gen.make_chunks(src.units)), {}
    assert total >= 4
    with pytest.raises(gen.GenerateError, match="limit reached"):
        gen.generate([src], "claude", call=call, written=written)
    first, broken[0] = len(written), False
    assert 1 <= first < total and 2 <= most[0] <= 3
    asked.clear()
    doc = gen.generate([src], "claude", call=call, written=written)
    assert len(asked) == total - first and "Other parts cover: Topic" in asked[0]
    order = [s["source_ids"][0] for s in doc["sections"] if s.get("source_ids")]
    assert order == sorted(order) and len(order) == len(src.units)
    asked.clear()
    gen.generate([src], "claude", call=call, written=written)  # the same again means: write a new version
    assert len(asked) == total
    most[0] = 0
    gen.generate([src], "the local model", call=call)
    assert most[0] == 1


def test_cancel_stops_every_part(tmp_path):
    cancel = threading.Event()

    def call(provider, prompt, halt, tick):
        cancel.set()
        assert halt.is_set()
        raise gen.Cancelled()
    with pytest.raises(gen.Cancelled):
        gen.generate([many_parts(tmp_path)], "claude", cancel=cancel, call=call)


def test_app_reports_ai_and_file_time_apart(monkeypatch):
    from notesmaker import server
    client = server.app.test_client()
    client.set_cookie(server.COOKIE, server.KEY, domain="127.0.0.1")
    job = {"state": "ready", "message": "", "fraction": 0, "result": None, "cancel": threading.Event(), "began": None, "built": None, "ended": None, "usage": server.Usage(), "desk": None}
    monkeypatch.setitem(server.jobs, "t1", job)
    look = lambda: client.get("/api/job/t1", base_url="http://127.0.0.1").get_json()
    assert look()["seconds"] == {"ai": 0, "files": 0}

    def make(say):
        time.sleep(.3)
        say("Building the files", .9)
        time.sleep(.1)
        return {}
    with server.app.app_context():
        server.start(job, make)
    assert look()["state"] == "running"
    time.sleep(.7)
    end = look()
    # The Windows clock moves in steps of 16 ms.
    assert end["state"] == "done" and .28 <= end["seconds"]["ai"] < .39 and .08 <= end["seconds"]["files"] < .2
    assert look()["seconds"] == end["seconds"]  # the clock stops at the end


MOVING = {  # one valid example of each kind: labels, values, links, captions
    "neural_network": (["Pixels", "Hidden", "Digit"], [784, 5, 3], [], []), "backpropagation": (["Input", "Hidden 1", "Hidden 2", "Output"], [3, 4, 4, 2], [], []),
    "gradient_descent": ([], [4, 0.2], [], []), "line_fit": (["Hours", "Marks"], [1, 52, 2, 55, 3, 61, 4, 64, 5, 71], [], []), "clusters": ([], [3], [], []),
    "attention": (["The", "animal", "slept", "because", "it", "was", "tired"], [5, .05, .55, .05, .05, .15, .05, .1], [], []), "convolution": ([], [1, 0, -1, 1, 0, -1, 1, 0, -1], [], []),
    "sampling": ([], [50, 10, 25], [], []), "sorting": ([], [7, 3, 9, 1, 5], [], []), "binary_search": ([], [23, 4, 8, 15, 16, 23, 42, 57], [], []),
    "stack": (["push main()", "push f()", "push g()", "pop", "pop"], [], [], []), "queue": (["add A", "add B", "remove", "add C", "remove"], [], [], []),
    "cycle": (["Collect data", "Train model", "Deploy", "Monitor drift"], [], [], ["Gather **fresh** data.", "Fit the model."]),
    "graph": (["User query", "Dense search", "Sparse search", "Rank fusion", "Language model", "Answer"], [1, 2, 3, 4, 5, 6], [(1, 2), (1, 3), (2, 4), (3, 4), (4, 5), (5, 6)], ["The user asks.", "Vectors are compared.", "Words are matched."]),
}


def moving(kind, **change):
    labels, values, links, captions = MOVING[kind]
    return {"type": "animate", "origin": "added", "kind": kind, "title": kind.replace("_", " ").capitalize(), "labels": labels, "values": values,
            "links": [{"from": a, "to": b} for a, b in links], "captions": captions, "notice": "Watch what moves.", **change}


def test_every_animation_draws_and_bad_data_never_does():
    assert set(MOVING) == set(animate.KINDS)
    for kind in MOVING:
        s = animate.scene(moving(kind))
        names = {name for name, _, _ in s.items}
        assert 3 <= len(s.frames) <= 30 and all(f["say"].strip() and set(f["set"]) <= names for f in s.frames), kind
        json.dumps(s.items, allow_nan=False), json.dumps(s.frames, allow_nan=False)
        for bad in ([], [float("1e300")] * 3, [0], [-1, -1], [2.5] * 40):
            for labels in ([], ["", ""], ["x"] * 40):
                b = animate.checked(moving(kind, values=bad, labels=labels, links=[{"from": 0, "to": 99}]))
                if b["type"] == "animate":
                    animate.scene(b)
    says = lambda kind, **c: [f["say"] for f in animate.scene(moving(kind, **c)).frames]
    assert says("sorting")[-1] == "Sorted: 1, 3, 5, 7, 9." and "place 5" in says("binary_search")[-1] and "not in the list" in says("binary_search", values=[5, 1, 2, 9])[-1]
    assert "too large" in says("gradient_descent", values=[2, 1.1])[-1] and "side to side" in says("gradient_descent", values=[2, 1])[-1]
    assert "w = 2.4" in says("gradient_descent")[1] and "Slope 4.7, intercept 46.5" in says("line_fit")[-1] and "/ √25 = 2." in says("sampling")[-1]
    assert animate.checked(moving("graph", links=[]))["type"] == "flow" and animate.checked(moving("stack", labels=["pop", "push A"])) == {"type": "paragraph", "origin": "added", "text": "Watch what moves."}


def test_animations_in_every_output_and_never_in_student_solutions(tmp_path):
    blocks = [moving(k) for k in MOVING] + [moving("cycle", origin="answer", captions=["SECRETSTEP"])]
    raw = {"title": "Moving", "sections": [{"title": "All", "source_ids": [], "blocks": [*blocks, moving("sorting", origin="source")]}]}
    title, sections = gen.check_answer(raw, set(), {})
    assert sections[0]["blocks"][-1]["origin"] == "added"
    doc = gen.assemble(title, sections, [], {})
    res = pipeline.build(doc, ("html", "tex"), tmp_path, tmp_path)
    page = lambda n: Path(res["folder"], n).read_text("utf-8")
    assert page("notes-student.html").count("data-scene=") == len(MOVING) + 1 and "SECRETSTEP" in page("notes-teacher.html") + page("notes-teacher.tex")
    assert "SECRETSTEP" not in page("notes-student.html") + page("notes-student.tex") and r"\begin{enumerate}" in page("notes-student.tex")
    assert not res["warnings"], res["warnings"]


@pytest.mark.parametrize("block", [slider_block(), {"type": "equation", "origin": "added", "latex": "q = 1"},
                                   {"type": "worked", "origin": "added", "title": "t", "problem": "p", "steps": [{"text": "s", "latex": "q = 1"}], "answer": "a", "check": ""}])
def test_every_display_formula_is_drawn(block, tmp_path):
    doc = gen.assemble("T", [{"title": "A", "source_ids": [], "blocks": [block]}], [], {})
    res = pipeline.build(doc, ("html", "tex"), tmp_path, tmp_path)
    for name in ("notes-teacher.html", "notes-teacher.tex"):
        assert "[unclear equation]" not in Path(res["folder"], name).read_text("utf-8")


def test_new_lines_and_commands_escaped_twice():
    clean = lambda text, spec=gen._S: gen._clean(text, spec)
    assert clean(r"Average:\n\(\frac{4}{2}\) = 2\n\n(b) Next\nVectors\r\n- one") == "Average:\n\\(\\frac{4}{2}\\) = 2\n\n(b) Next\nVectors\n- one"
    same = r"Use `print('a\n')`, \(\nu \ne \nabla f\) and C:\new\names"
    assert clean(same) == same and clean(r"\\(\\frac{1}{2}\\)") == r"\(\frac{1}{2}\)"
    assert clean(r"import x\nprint('a\n')", gen._CODE) == "import x\nprint('a\\n')" and clean("a = 1\nprint('\\n')", gen._CODE) == "a = 1\nprint('\\n')"
    keep = r"\begin{aligned} a &= \nu \\\text{so} \\ b &\ne \nmid \end{aligned}"
    assert clean(keep, gen._TEX) == keep and clean(r"\\frac{1}{2}\n", gen._TEX) == "\\frac{1}{2}\n"
    assert gen._clean({"latex": "\nabla L"}, {"properties": {"latex": gen._TEX}}) == {"latex": r"\nabla L"}


def test_about_opens_from_the_header():
    from notesmaker import server
    page = (Path(server.__file__).parent / "web/app.html").read_text("utf-8")
    assert page.index('id="about"') < page.index('id="theme"') and "<footer" not in page and 'href="https://github.com/princenrvl" target="_blank" rel="noopener"' in page


# ---------- free images from the web ----------

def commons_page(n, licence="cc0", **more):
    info = {"License": licence, "LicenseShortName": licence.upper(), "Artist": '<figure>me</figure><a href="/x">Ann <b>B</b></a> (talk)', "ImageDescription": f"About {n} & more", "Restrictions": "", **more}
    return {"pageid": n, "index": n, "title": f"File:Pic_{n}.svg", "imageinfo": [{"mime": "image/svg+xml", "width": 800, "thumburl": f"https://thumb.wikimedia.org/{n}.png?utm=1",
            "extmetadata": {k: {"value": v} for k, v in info.items()}}]}


@pytest.fixture
def commons(monkeypatch):
    import io
    from PIL import Image
    from notesmaker import pictures
    state = {"pages": [commons_page(1), commons_page(2, "cc-by-sa-4.0"), commons_page(3, Restrictions="trademarked"), commons_page(4, "pd")], "busy": 0, "asked": []}

    class Reply:
        def __init__(self, data): self.status, self.data = 200, data
        def read(self, most): return self.data

    def fake(base, path, **kw):
        state["asked"].append(base + path)
        if "openverse" in base:
            return Reply(json.dumps({"results": [{"foreign_landing_url": f"https://commons.wikimedia.org/w/index.php?curid={n}"} for n in (4, 1, 2)]}).encode())
        if state["busy"]:
            state["busy"] -= 1
            return Reply(b'{"error":{"code":"cirrussearch-too-busy-error"}}')
        if "api.php" in path:
            return Reply(json.dumps({"query": {"pages": state["pages"]}}).encode())
        buf = io.BytesIO()
        Image.new("RGB", (40, 30), (int(path[1]), 0, 0)).save(buf, "PNG")
        return Reply(buf.getvalue())
    monkeypatch.setattr(pictures, "_open", fake)
    get = pictures._get
    monkeypatch.setattr(pictures, "_get", lambda base, path, check, waits=(0, 0): get(base, path, check, [0 for _ in waits]))
    return state


def picture_doc():
    text = lambda t, origin="source": {"type": "paragraph", "origin": origin, "text": t}
    section = lambda title, *blocks: {"title": title, "source_ids": [], "sources": [], "blocks": list(blocks), "notes": []}
    return {"title": "T", "images": {}, "units": [], "warnings": [], "coverage": {"total": 0, "unused": [], "partly": [], "unused_images": []},
            "sections": [section("Solved", text("Q"), text("A", "answer")), section("Nets", text("n")), section("Trees", text("t"))]}


def picture_ai(picks):
    replies = [{"searches": [{"section": i, "words": "neural net!"} for i in (1, 2, 3)]}, {"picks": picks}]
    seen = []

    def call(provider, prompt, cancel, tick, schema):
        seen.append(prompt)
        return replies.pop(0)
    return call, seen


def test_free_images_are_checked_numbered_and_credited(commons, tmp_path):
    from notesmaker import pictures
    commons["busy"] = 1
    commons["pages"][3]["imageinfo"][0]["extmetadata"]["Artist"]["value"] = "Иван"
    commons["pages"].append({**commons_page(5), "title": "File:Net-ru.svg"})
    call, seen = picture_ai([{"section": 2, "file": 1}, {"section": 3, "file": 4}, {"section": 3, "file": 1}, {"section": 1, "file": 1}, {"section": 2, "file": 99}])
    doc = pictures.add(picture_doc(), "claude", tmp_path / "in", lambda *a: None, None, call)
    assert "Pic_2" not in seen[1] and "Pic_3" not in seen[1] and "Solved" not in seen[1]  # not free, a trademark, and a solution
    assert [im["credit"]["creator"] for im in doc["images"].values()] == ["Ann B", "Иван"] and "Net-ru" not in seen[1]
    assert [im["credit"]["licence"] for im in doc["images"].values()] == ["CC0", "Public domain"]
    res = pipeline.build(doc, ("tex", "html"), tmp_path, tmp_path / "in")
    for edition in pipeline.EDITIONS:
        page, tex = (Path(res["folder"], f"notes-{edition}.{x}").read_text("utf-8") for x in ("html", "tex"))
        assert "<figcaption>Figure 1: <a href=" in page and "Figure 2: " in page and page.rindex(pictures.TITLE) > page.index("Figure 2: ")
        assert r"{Figure 1: \url{https://commons.wikimedia.org/?curid=1}}" in tex and tex.index(r"\section{Image credits}") > tex.index("Trees")
        assert "Иван" in page and "by the creator named on the page of the image. Public domain" in tex and "[U+" not in tex
        assert "No copyright infringement is intended" in page and "No copyright infringement is intended" in tex
    doc["sections"][1]["blocks"] = [b for b in doc["sections"][1]["blocks"] if b["type"] != "image"]  # the teacher deletes figure 1
    assert [(n, c["url"][-1]) for n, c in pictures.credits(pictures.number(doc))] == [(1, "4")]


def test_openverse_helps_when_commons_is_busy(commons):
    from notesmaker import pictures
    commons["busy"], commons["pages"] = 1, commons["pages"][::3] + commons["pages"][1:2]
    assert [p["title"] for p in pictures.search("neural net")] == ["Pic_4", "Pic_1"]  # its order, and the licence read on Commons
    assert "pageids=4%7C1%7C2" in commons["asked"][-1]


def test_images_never_lose_the_notes(commons, tmp_path):
    from notesmaker import pictures
    add = lambda call: pictures.add(picture_doc(), "claude", tmp_path, lambda *a: None, None, call)
    commons["busy"] = 99
    doc = add(picture_ai([])[0])
    assert not doc["images"] and "too busy" in doc["warnings"][0] and len(doc["sections"]) == 3
    commons["busy"], commons["pages"] = 0, []
    assert "no public domain or CC0 image was found" in add(picture_ai([])[0])["warnings"][0]
    assert "could not be used" in add(lambda *a: {})["warnings"][0]
    page = HtmlRenderer(picture_doc(), MathBank(picture_doc()), "student", tmp_path).render()
    assert pictures.TITLE not in page


# ---------- commands on this computer ----------

def fake_command(folder, name, body):
    """A stand-in for claude or copilot: a script for sh, or a .cmd file as npm makes them on Windows."""
    (folder / "body.py").write_text("import json, sys\nprompt = sys.stdin.buffer.read().decode('utf-8')\n" + body, encoding="utf-8")
    path = folder / (name + (".cmd" if tools.WINDOWS else ""))
    path.write_text(f'@"{sys.executable}" "%~dp0body.py" %*\r\n' if tools.WINDOWS else f'#!/bin/sh\nexec "{sys.executable}" "{folder}/body.py" "$@"\n')
    path.chmod(0o755)
    return str(path)


def test_labelled_arrow_is_drawn():
    doc = {"title": "", "sections": [{"title": "", "blocks": [{"type": "equation", "origin": "source", "latex": r"A \xrightarrow{\text{light}} B"}]}]}
    assert not MathBank(doc).rejected


def test_json_with_single_backslashes_is_read():
    raw = 'x {"a": "\\mathrm{C} \\\\text{d} \\u00e9 \\"q\\" \\underline{u} \\( x \\)"} y'
    assert gen.read_json(raw) == {"a": r'\mathrm{C} \text{d} é "q" \underline{u} \( x \)'}
    with pytest.raises(gen.GenerateError, match="incomplete"):
        gen.read_json('{"a": ')


def test_copilot_answers_through_its_command(tmp_path, monkeypatch):
    exe = fake_command(tmp_path, "copilot", "assert sys.argv[-2:] == ['--available-tools', 'none'], sys.argv\nassert 'é' in prompt and 'JSON Schema' in prompt\n"
                                            "sys.stdout.buffer.write('Here: {\"title\": \"é\"}'.encode())")
    monkeypatch.setattr(tools, "find", lambda name: exe)
    assert gen._call("copilot", "é", None, lambda s: None) == {"title": "é"}
    fake_command(tmp_path, "copilot", "sys.exit('Error: No authentication information found.')")
    with pytest.raises(gen.GenerateError, match="copilot is not signed in"):
        gen._call("copilot", "x", None, lambda s: None)


@pytest.mark.skipif(not tools.WINDOWS, reason="only npm on Windows installs a .cmd file")
def test_claude_from_npm_on_windows(tmp_path, monkeypatch):
    exe = fake_command(tmp_path, "claude", "assert '--json-schema' not in sys.argv and 'JSON Schema' in prompt\nprint(json.dumps({'result': '{\"title\": \"T\"}'}))")
    monkeypatch.setattr(tools, "find", lambda name: exe)
    assert gen._call("claude", "x", None, lambda s: None) == {"title": "T"}


def test_expired_sign_in_is_renewed_from_the_app(tmp_path, monkeypatch):
    from notesmaker import server
    expired = "Failed to authenticate: this login reached its time limit and cannot be renewed."
    assert "needs you to sign in" in gen._explain("claude", expired) and "codex login" in gen._explain("codex", "Not logged in")
    client = server.app.test_client()
    client.set_cookie(server.COOKIE, server.KEY, domain="127.0.0.1")
    look = lambda: client.get("/api/signin/claude", base_url="http://127.0.0.1").get_json()
    begin = lambda: client.post("/api/signin/claude", base_url="http://127.0.0.1").status_code
    body = """import os, time
from pathlib import Path
here = Path(__file__).parent
if sys.argv[1:] == ["auth", "status"]:
    print(json.dumps({"loggedIn": (here / "in").exists()}, indent=2)); sys.exit(not (here / "in").exists())
assert sys.argv[1:] == ["auth", "login"]
print("visit: https://example.com/?state=SECRET")
while not (here / "go").exists(): time.sleep(.05)
if (here / "go").read_text() == "bad": sys.exit("Login failed: denied")
(here / "in").touch()
"""
    exe = fake_command(tmp_path, "claude", body)
    monkeypatch.setattr(tools, "find", lambda name: exe)
    assert look() == {"signed": False, "waiting": False, "error": ""}
    assert begin() == 200 and look()["waiting"]
    first = server.login.proc
    assert begin() == 200 and first.wait(5) is not None and look()["waiting"]  # a second click replaces the first page
    (tmp_path / "go").write_text("bad")
    end = wait_for(lambda: (s := look()) and not s["waiting"] and s)
    assert not end["signed"] and "Login failed: denied" in end["error"] and "SECRET" not in end["error"]
    (tmp_path / "go").write_text("ok")
    assert begin() == 200
    assert wait_for(lambda: (s := look()) and not s["waiting"] and s) == {"signed": True, "waiting": False, "error": ""}
    assert client.post("/api/signin/copilot", base_url="http://127.0.0.1").status_code == 404
    monkeypatch.setattr(tools, "find", lambda name: None)
    assert begin() == 400 and look()["signed"] is None


# ---------- what the AI used ----------

COPILOT_USE = {"totalNanoAiu": 77942000, "modelMetrics": {"m-1": {"usage": {"inputTokens": 9322, "outputTokens": 17, "cacheReadTokens": 1792, "reasoningTokens": 9}}}}


def test_usage_of_each_command(tmp_path, monkeypatch):
    from notesmaker.usage import Usage
    seen = Usage()
    use = lambda name, body: monkeypatch.setattr(tools, "find", lambda n, exe=fake_command(tmp_path, name, body): exe)
    ask = lambda name: gen._call(name, "x", None, lambda s: None, note=seen.add)
    reply = {"structured_output": {"title": "T"}, "result": '{"title": "T"}', "total_cost_usd": .0072, "modelUsage": {"claude-x": {}},
             "usage": {"input_tokens": 2, "cache_creation_input_tokens": 1761, "cache_read_input_tokens": 649, "output_tokens": 11}}
    use("claude", f"print(json.dumps({reply!r}))")
    ask("claude")
    one = seen.calls.pop()
    assert (one["model"], one["input"], one["cached"], one["output"], one["cost"]) == ("claude-x", 2412, 649, 11, .0072) and one["seconds"] > 0
    use("codex", "assert '--json' in sys.argv\nopen(sys.argv[sys.argv.index('-o') + 1], 'w').write('{\"title\": \"T\"}')\n"
                 "print('{\"type\":\"turn.completed\",\"usage\":{\"input_tokens\":12348,\"cached_input_tokens\":9600,\"output_tokens\":6}}')")
    ask("codex")
    one = seen.calls.pop()
    assert (one["input"], one["cached"], one["output"]) == (12348, 9600, 6) and "cost" not in one
    count = f"open(sys.argv[sys.argv.index('--usage-output-file') + 1], 'w').write(json.dumps({COPILOT_USE!r}))\n"
    use("copilot", count + "print('{\"title\": \"T\"}')")
    ask("copilot")
    assert seen.calls[0]["credits"] == .077942 and seen.calls[0]["input"] == 9322
    use("copilot", count + "print('no notes')")  # an answer that cannot be used was still paid for
    with pytest.raises(gen.GenerateError):
        ask("copilot")
    use("copilot", "if '--usage-output-file' in sys.argv: sys.exit(\"error: unknown option '--usage-output-file'\")\nprint('{\"title\": \"T\"}')")  # an older version
    assert ask("copilot") == {"title": "T"}
    total = seen.total()
    assert (total["calls"], total["silent"], total["input"], total["models"]) == (3, 1, 18644, ["m-1"]) and "0.16 AI credits" in seen.line()
    assert Usage().total()["input"] is None


def test_codex_error_does_not_show_the_notes(tmp_path, monkeypatch):
    exe = fake_command(tmp_path, "codex", "print('{\"type\":\"item.completed\",\"item\":{\"text\":\"a neural network connection\"}}')\nprint('{\"type\":\"error\",\"message\":\"Model X is not supported.\"}')\nsys.exit(1)")
    monkeypatch.setattr(tools, "find", lambda name: exe)
    with pytest.raises(gen.GenerateError, match="^codex cannot use this model .* It said: Model X is not supported.$"):
        gen._call("codex", "x", None, lambda s: None)


def test_usage_of_web_answers():
    from notesmaker import web_ai
    lines = [b'data: {"choices":[{"delta":{"content":"{}"}}],"usage":{"prompt_tokens":5,"completion_tokens":1}}', b'data: {"choices":[],"usage":{"prompt_tokens":5,"completion_tokens":9}}', b"data: [DONE]"]
    assert web_ai._read(lines) == ("{}", None, {"input": 5, "output": 9})
    assert web_ai._read([b'{"message":{"content":"{}"},"done_reason":"stop","prompt_eval_count":7,"eval_count":3}']) == ("{}", "stop", {"input": 7, "output": 3})


# ---------- copy and paste with Copilot ----------

def wait_for(look):
    for _ in range(100):
        if look():
            return look()
        time.sleep(.05)
    raise AssertionError("nothing came")


def in_background(work):
    box = {}

    def run():
        try:
            box["value"] = work()
        except Exception as exc:
            box["error"] = exc
    box["thread"] = threading.Thread(target=run, daemon=True)
    box["thread"].start()
    return box


def test_copy_and_paste_in_pieces():
    from notesmaker import paste
    used = []
    desk = paste.Desk(lambda **k: used.append(k))
    prompt = "RULES\n" + "line of text\n" * 1200
    box = in_background(lambda: desk.call("x", prompt, None, lambda s: None))
    ask = wait_for(desk.show)
    assert len(ask["messages"]) == 3 and all(len(m) < 8000 for m in ask["messages"])
    assert "Reply only: OK" in ask["messages"][0] and "Reply only: OK" not in ask["messages"][-1] and "json code block" in ask["messages"][-1]
    assert "".join(m.split("\n\n", 1)[1] for m in ask["messages"]).startswith(prompt)
    with pytest.raises(gen.GenerateError, match="copy button"):
        desk.give(ask["id"], "Here are your notes!")
    answer = json.dumps({"title": r"A \frac{1}{2} {b}", "sections": []})
    for cut in range(1, len(answer)):
        assert paste.state(answer[:cut])[0] == "more", answer[:cut]
    slip = answer.replace('"title": "', '"title": ')  # Copilot sometimes forgets the opening quote
    assert gen.read_json(slip) == json.loads(answer) and paste.state(slip)[0] == "done" and paste.state(slip[:-3])[0] == "more"
    with pytest.raises(gen.GenerateError, match='near this text: {"title" "A '):
        desk.give(ask["id"], answer.replace('"title":', '"title"'))
    assert desk.give(ask["id"], "```json\r\n" + answer[:14] + "\r\n```") == "more" and desk.show()["pieces"] == 1
    for wrong in ('x", and here is the rest of the notes', "Sorry, I cannot do that"):
        with pytest.raises(gen.GenerateError, match="Start this answer again"):
            desk.give(ask["id"], wrong)
    assert desk.give(ask["id"], "```json\n" + answer[14:] + "\n```\n") == "done"
    box["thread"].join(5)
    assert box["value"] == json.loads(answer) and used[0]["estimated"] and desk.show() is None
    again = in_background(lambda: desk.call("x", prompt + "\n\nYour last answer had these faults.\n- Q3", None, lambda s: None))
    ask = wait_for(desk.show)
    assert ask["again"] and len(ask["messages"]) == 1 and ask["messages"][0].startswith("Your last answer") and "RULES" not in ask["messages"][0]
    desk.skip()
    again["thread"].join(5)
    assert isinstance(again["error"], gen.GenerateError)


def test_copy_and_paste_through_the_app(tmp_path, monkeypatch):
    from notesmaker import server
    monkeypatch.setattr(server, "uploads", str(tmp_path))
    monkeypatch.setattr(server, "OUTPUT", tmp_path / "out")
    client = server.app.test_client()
    client.set_cookie(server.COOKIE, server.KEY, domain="127.0.0.1")
    at = {"base_url": "http://127.0.0.1"}
    text = "\n\n".join(f"# Topic {i}\n\n" + "Plants turn light and water into glucose and oxygen. " * 50 for i in range(2))
    job = client.post("/api/extract", data={"files": (io.BytesIO(text.encode()), "a.md")}, **at).get_json()
    assert job["pastes"] == 2 and job["calls"] == 1
    url, look = "/api/paste/" + job["job"], lambda: client.get("/api/job/" + job["job"], **at).get_json()
    client.post("/api/generate/" + job["job"], json={"output": "html", "provider": "paste"}, **at)
    for n in (1, 2):
        ask = wait_for(lambda: (look()["paste"] or {}).get("id") == n and look()["paste"])
        assert ask["round"] == [n, 2] and ask["saved"] == (n == 2)
        if n == 2:  # the page looks much the same, so the first answer is easily pasted again
            assert "already used" in client.post(url + "/answer", json={"id": n, "text": json.dumps(notes)}, **at).get_json()["error"]
        uid = re.search(r"=== UNIT (\w+)", "".join(ask["messages"]))[1]
        notes = {"title": "Plants", "sections": [{"title": f"T{n}", "source_ids": [uid], "blocks": [{"type": "paragraph", "origin": "source", "text": f"Topic 0 1. Plants turn light and water into glucose and oxygen."}]}]}
        assert client.post(url + "/answer", json={"id": n, "text": "hello"}, **at).status_code == 400
        assert client.post(url + "/answer", json={"id": n, "text": json.dumps(notes)}, **at).get_json() == {"state": "done"}
    end = wait_for(lambda: look()["state"] != "running" and look())
    assert end["state"] == "done" and end["paste"] is None and end["usage"]["calls"] == 2 and end["usage"]["estimated"], end["message"]
    client.post("/api/generate/" + job["job"], json={"output": "html", "provider": "paste"}, **at)
    wait_for(lambda: look()["paste"])
    client.post("/api/cancel/" + job["job"], json={}, **at)
    assert wait_for(lambda: look()["state"] != "running" and look())["state"] == "cancelled"


# ---------- scanned pages, photos, My notes, new version ----------

def page_picture(text):
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("RGB", (1200, 700), "white")
    ImageDraw.Draw(im).multiline_text((80, 80), text, fill="black", font=ImageFont.load_default(48), spacing=30)
    return im


WORDS = "Gradient descent\nmoves downhill step by step\nuntil the error stops falling"


@pytest.mark.skipif(sys.platform != "darwin" and not tools.WINDOWS, reason="text recognition is part of macOS and Windows")
def test_text_in_pictures_is_read(tmp_path):
    page_picture(WORDS).save(tmp_path / "a.png")
    page_picture("Second page").save(tmp_path / "b.png")
    a, b = ex.ocr.read([tmp_path / "a.png", tmp_path / "b.png"])
    assert "Gradient descent" in a and "step by step" in a and "Second page" in b


def test_scanned_pages_and_photos_become_text(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(ex.ocr, "read", lambda paths: seen.append([Path(p).is_file() for p in paths]) or ["Text of the page"] * (len(paths) - 1) + ["" if len(paths) > 1 else "Text of the page"])
    first, second = page_picture("one"), page_picture("two")
    first.save(tmp_path / "scan.pdf", save_all=True, append_images=[second])
    src = ex.extract(tmp_path / "scan.pdf", "f1", tmp_path)
    assert [u["label"] for u in src.units] == ["scan.pdf, page 1"] and seen == [[True, True]]
    assert "scanned page(s) 1 " in src.warnings[0] and "check" in src.warnings[0] and "page(s) 2" in src.warnings[1]
    first.save(tmp_path / "board.jpg")
    src = ex.extract(tmp_path / "board.jpg", "f1", tmp_path)
    assert src.units[0]["text"] == "Text of the page" and "handwriting" in src.warnings[0]
    (tmp_path / "bad.png").write_bytes(b"not a picture")
    with pytest.raises(ex.ExtractError, match="damaged"):
        ex.extract(tmp_path / "bad.png", "f1", tmp_path)

    def broken(paths):
        raise ex.ocr.OcrError("No recognition here.")
    monkeypatch.setattr(ex.ocr, "read", broken)
    for name in ("scan.pdf", "board.jpg"):
        with pytest.raises(ex.ExtractError, match="No recognition here"):
            ex.extract(tmp_path / name, "f1", tmp_path)


def app_client(server):
    client = server.app.test_client()
    client.set_cookie(server.COOKIE, server.KEY, domain="127.0.0.1")
    return client, {"base_url": "http://127.0.0.1"}


def test_earlier_notes_open_again(tmp_path, monkeypatch):
    from notesmaker import server
    res, _ = finished(tmp_path)
    out = Path(res["folder"]).parent
    monkeypatch.setattr(server, "OUTPUT", out)
    (out / "broken").mkdir()
    (out / "broken" / "notes.json").write_text("{")
    for n in (2, 10):
        (Path(res["folder"]) / f"question-paper-{n}-student.html").write_text("x")
    old = Path(res["folder"], "notes.json")
    doc = json.loads(old.read_text("utf-8"))
    client, at = app_client(server)
    [note] = client.get("/api/library", **at).get_json()["notes"]
    assert note["title"] == res["title"]
    new = client.post("/api/open", json={"name": note["name"]}, **at).get_json()
    assert new["files"] == {**res["files"], "paper-student.html": "question-paper-10-student.html"}
    assert new["coverage"] == res["coverage"] and not new["undo"]
    assert client.get(f"/file/{new['job']}/teacher.html", **at).status_code == 200
    saved = client.get("/api/notes/" + new["job"], **at).get_json()
    assert pipeline.change(new, "save", {"title": "Changed later", "sections": saved["sections"]})["title"] == "Changed later"
    for name in ("../out", "broken", str(tmp_path), "", None):
        assert client.post("/api/open", json={"name": name}, **at).status_code == 404
    # notes made before version 2.2
    for key in ("units", "brand"):
        doc.pop(key, None)
    for s in doc["sections"]:
        s.pop("source_ids", None)
    old.write_text(json.dumps(doc), "utf-8")
    assert client.post("/api/open", json={"name": note["name"]}, **at).status_code == 200
    Path(res["folder"], "notes-teacher.html").unlink()
    assert client.post("/api/open", json={"name": note["name"]}, **at).status_code == 400


def test_version_is_shown_and_newer_ones_are_announced(monkeypatch):
    from notesmaker import server
    client, at = app_client(server)
    page = client.get("/", **at).get_data(as_text=True)
    assert f"<title>NRVL_NotesMaker {tools.VERSION}</title>" in page and f"Version {tools.VERSION}<" in page and "@VERSION@" not in page

    for tag, newer in (("v99.0", True), ("v2.100", True), (f"v{tools.VERSION}", False), ("v1.9.9", False)):
        releases(monkeypatch, release(tag))
        assert client.get("/api/update", **at).get_json()["newer"] is newer, tag
    for bad in (b"{}", b"[]", b'[{"tag_name": "latest"}]', b"<html>"):
        monkeypatch.setattr(update, "_open", lambda *a, bad=bad, **k: Reply(bad))
        assert client.get("/api/update", **at).status_code == 503


class Reply(io.BytesIO):
    status = 200


def release(tag, body="", **more):
    file = {"name": update.INSTALLER, "size": 5, "digest": "sha256:" + "a" * 64, "browser_download_url": update.FILES + f"{tag}/{update.INSTALLER}", **more}
    return {"tag_name": tag, "draft": False, "prerelease": False, "body": body, "assets": [file]}


def releases(monkeypatch, *found):
    monkeypatch.setattr(update, "_open", lambda *a, **k: Reply(json.dumps(found).encode()))


def test_update_shows_the_changes_of_every_newer_version(monkeypatch):
    monkeypatch.setattr(update, "INSTALLED", True)
    monkeypatch.setattr(tools, "VERSION", "3.0")
    hidden = {**release("v9.0"), "prerelease": True}
    releases(monkeypatch, release("v3.0", "**New in 3.0**\n- Old"), release("v3.10", "**New in 3.10**\r\n- **Slides:** first\r\n- Second\r\n\r\n**Install on a Mac**\r\n1. Drag"),
             release("v3.9", "**New in 3.9:** small fixes.\n\n**New in 3.8**\n- Older"), hidden)
    info = update.look()
    assert info["latest"] == "3.10" and info["news"] == [{"version": "3.10", "text": "- **Slides:** first\n- Second"}, {"version": "3.9", "text": "small fixes."}]
    assert info["file"]["sha256"] == "a" * 64
    for change in ({"browser_download_url": "https://example.com/x.dmg"}, {"digest": None}, {"digest": "md5:1"}, {"size": 0}, {"name": "other.zip"}):
        releases(monkeypatch, release("v3.1", **change))
        assert update.look()["file"] is None, change


def packed(tmp_path, data=b"installer" * 9999):
    path = tmp_path / "source.bin"
    path.write_bytes(data)
    return {"url": path.as_uri(), "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def test_only_the_right_download_is_kept(tmp_path):
    good, to, no = packed(tmp_path), tmp_path / "got", threading.Event()
    update.download(good, to, lambda *a: None, no)
    assert to.read_bytes() == b"installer" * 9999
    for wrong in ({"sha256": "0" * 64}, {"size": good["size"] - 1}, {"size": good["size"] + 1}):
        with pytest.raises(gen.GenerateError, match="not installed"):
            update.download({**good, **wrong}, to, lambda *a: None, no)
        assert not to.exists()
    with pytest.raises(gen.GenerateError, match="download stopped"):
        update.download({**good, "url": (tmp_path / "none").as_uri()}, to, lambda *a: None, no)
    no.set()
    with pytest.raises(gen.Cancelled):
        update.download(good, to, lambda *a: None, no)


def test_download_tries_every_address(monkeypatch):
    tried = []

    class Secure:
        def wrap_socket(self, sock, server_hostname):
            assert server_hostname == "files.test"
            if sock.at != "3.3.3.3":
                raise ConnectionResetError("blocked")
            return sock

    class Plain:
        def __init__(self, at):
            self.at = at
            tried.append(at)

        def close(self):
            tried.append("closed")
    monkeypatch.setattr(update.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", (ip, 443)) for ip in ("1.1.1.1", "2.2.2.2", "3.3.3.3")])
    monkeypatch.setattr(update.socket, "create_connection", lambda at, timeout: Plain(at[0]))
    link = update._EveryAddress("files.test")
    link._context = Secure()
    link.connect()
    assert tried == ["1.1.1.1", "closed", "2.2.2.2", "closed", "3.3.3.3"] and link.sock.at == "3.3.3.3"


def test_a_failed_swap_keeps_the_old_app(tmp_path):
    app, new, old = tmp_path / "A.app", tmp_path / "new.app", tmp_path / "old.app"
    app.mkdir()
    (app / "version").write_text("old")
    with pytest.raises(gen.GenerateError, match="did not let"):
        update.swap(app, new, old)
    assert (app / "version").read_text() == "old" and not old.exists()
    new.mkdir()
    (new / "version").write_text("new")
    update.swap(app, new, old)
    assert (app / "version").read_text() == "new" and (old / "version").read_text() == "old"


def test_update_through_the_app(tmp_path, monkeypatch):
    from notesmaker import server
    ended, client_at = [], app_client(server)
    client, at = client_at
    monkeypatch.setattr(server, "updater", update.Update())
    monkeypatch.setattr(server, "WORK", tmp_path)
    monkeypatch.setattr(server.signal, "raise_signal", ended.append)
    state = lambda: client.get("/api/update/state", **at).get_json()
    assert client.post("/api/update", **at).status_code == 503  # nothing was found yet
    releases(monkeypatch, release("v99.0"))
    assert client.get("/api/update", **at).get_json()["install"] is False and client.post("/api/update", **at).status_code == 503  # not an installed app
    monkeypatch.setattr(update, "INSTALLED", True)
    shown = client.get("/api/update", **at).get_json()
    assert shown["install"] is True and "file" not in shown
    monkeypatch.setitem(server.jobs, "x", {"state": "running"})
    assert client.post("/api/update", **at).status_code == 409
    monkeypatch.delitem(server.jobs, "x")

    def broken(*a):
        raise gen.GenerateError("No space.")
    monkeypatch.setattr(update, "install", broken)
    client.post("/api/update", **at)
    assert wait_for(lambda: state()["state"] == "failed" and state())["message"] == "No space." and not ended
    monkeypatch.setattr(update, "install", lambda info, folder, say, cancel: say("Downloading", .5))
    client.post("/api/update", **at)
    wait_for(lambda: state()["state"] == "done")
    wait_for(lambda: ended)
    monkeypatch.setattr(update, "install", lambda info, folder, say, cancel: cancel.wait(9) and broken_off())
    def broken_off():
        raise gen.Cancelled()
    client.post("/api/update", **at)
    client.post("/api/update/cancel", **at)
    assert wait_for(lambda: state()["state"] == "cancelled") and len(ended) == 1


# ---------- solve a question paper ----------

def paper(*pages, notes=""):
    src = ex.Source("exam.pdf", "f1", ".")
    for n, text in enumerate(pages, 1):
        src.add(f"page {n}", text, notes)
    return src


def asked(*pages):
    units, found = ex.by_question(paper(*pages))
    return [u["label"].split(", ")[1] for u in units] if found else None


@pytest.mark.parametrize("first,second", [
    ("Q1. Are trees stable?", "Q2. Why?"), ("Q.1 Explain.", "Q.2 Why?"), ("**Question 1:** Explain.", "**Question 2:** Why?"), ("## QUESTION 1 is PCA linear?", "## QUESTION 2"),
    ("1. Explain.", "2. Why?"), ("1) Explain.", "2) Why?"), (r"1\. Explain.", r"2\. Why?"), ("**1.** Explain.", "**2.** Why?"), ("Ques No. 1 Explain.", "Ques No. 2 Why?")])
def test_question_numbers_are_found(first, second):
    if "is PCA" in first:  # "Question 1 is compulsory" is advice, not the question
        assert asked(first, second) == ["opening", "Q2"]
    else:
        assert asked(f"Exam, 20 marks\n\n{first}\na) part\n", f"rest of it\n{second}") == ["opening", "Q1", "Q2"]


def test_other_numbers_are_not_questions():
    assert asked("Instructions:\n1. Answer all.\n2. No phones.\n3. Write clearly.\n\n1. Explain.\n2. Why?") == ["opening", "Q1", "Q2"]
    assert asked("Note: answer all.\n1. Explain.\n2. Why?") == ["opening", "Q1", "Q2"]
    assert asked("1. Pick one.\n1) a\n2) b\n3) c\n2. Why?\n1.5 is the mean.\n~~~~\n3. code\n~~~~") == ["Q1", "Q2"]
    assert asked("Section A\n1. Explain.\n2. Why?\nSection B\n1. Prove.") == ["opening", "Q1", "Q2", "Q1 (Section B)"]
    assert gen._question({"label": "exam.pdf, Q1 (Section B)"}) == "Q1 (Section B)"
    assert asked("Q1. Explain.\nQ2. Use Table 1.\nQ1 again\nQ2 (continued)\nQ3 2024 sales fell.") == ["Q1", "Q2"]
    assert asked("No numbers here.") is None


def test_word_lists_that_start_again_are_still_separate_questions(tmp_path):
    md = "1. Read the table.\n\n    | a | b |\n    |---|---|\n    | 1 | 2 |\n\n    a) part\n\n2. Explain bagging.\n\n3. Run k-means.\n"
    subprocess.run([tools.find("pandoc"), "-f", "markdown", "-o", str(tmp_path / "p.docx")], input=md.encode(), check=True)
    units, found = ex.by_question(ex.extract(tmp_path / "p.docx", "f1", tmp_path / "img"))
    assert found and [u["label"] for u in units] == ["p.docx, Q1", "p.docx, Q2", "p.docx, Q3"]
    assert "2.  Explain bagging" in units[1]["text"] and "3.  Run k-means" in units[2]["text"]


def test_splitting_keeps_text_notes_and_the_file():
    src = paper("Head\n1. Explain [[IMAGE f1img1: plot]]", "more\n2. Why?", notes="private")
    before = json.dumps(src.units)
    units, _ = ex.by_question(src)
    assert json.dumps(src.units) == before and len({u["id"] for u in units}) == 3
    assert "IMAGE f1img1" in units[1]["text"] and "more" in units[1]["text"] and "private" in units[0]["notes"]
    assert "private" not in "".join(u["text"] for u in units)


def test_solving_has_its_own_rules_cache_and_warning(monkeypatch):
    prompts, written = [], {}

    def call(provider, prompt, cancel, tick, *a, **k):
        prompts.append(prompt)
        ids = re.findall(r"=== UNIT (\w+)", prompt)
        block = lambda origin, text: {"type": "paragraph", "origin": origin, "text": text}
        text = prompt.split("SOURCE BEGINS")[1].split("SOURCE ENDS")[0]
        return {"title": "Exam", "sections": [{"title": "One", "source_ids": ids, "blocks": [block("source", text), block("added", "the idea"), block("answer", "SECRET")]}]}

    src = paper("Compare the mean and the median of these salaries.\n- first point\n- second point")
    notes = gen.generate([src], "claude", call=call, written=written)
    solved = gen.generate([src], "claude", call=call, written=written, solve=True)
    assert len(prompts) == 2 and "VOICE:" not in prompts[0] and "VOICE:" in prompts[1]
    assert "IF THE SOURCE IS A QUESTION PAPER" in prompts[0] and "IF THE SOURCE IS A QUESTION PAPER" not in prompts[1] and "TEXT FORMAT" in prompts[1]
    assert not notes["warnings"] and "No question numbers" in solved["warnings"][0]
    assert "SECRET" not in json.dumps(gen.student_edition(solved)["sections"])
    from notesmaker import edit
    edit.redo(solved, 0, "", "claude", call=call)
    edit.redo({k: v for k, v in notes.items() if k != "solve"}, 0, "", "claude", call=call)  # notes made by an older version
    assert "VOICE:" in prompts[2] and "VOICE:" not in prompts[3]


def test_app_always_warns_about_mistakes():
    page = (Path(gen.__file__).parent / "web/app.html").read_text("utf-8")
    assert "AI can make mistakes." in page.split("</main>")[1].split("<script>")[0]  # outside both sides, so no window size hides it


# ---------- choosing a model ----------

def test_each_command_lists_its_models(tmp_path, monkeypatch):
    use = lambda name, body: monkeypatch.setattr(tools, "find", lambda n, exe=fake_command(tmp_path, name, body): exe)
    names = lambda provider: [m["model"] for m in gen.models(provider)]
    assert names("claude")[0] == "sonnet" and "opus" in names("claude")
    catalog = {"models": [{"slug": "gpt-a", "display_name": "GPT A", "visibility": "list"}, {"slug": "inner", "visibility": "hide"}, {"slug": "--bad", "visibility": "list"}]}
    use("codex", f"assert sys.argv[1:] == ['debug', 'models']\nprint(json.dumps({catalog!r}))")
    assert gen.models("codex") == [{"model": "", "name": "Default model"}, {"model": "gpt-a", "name": "GPT A"}]
    shown = '  `mode`: a mode\n    - "plan"\n\n  `model`: AI model to use\n    - "m-1"\n    - "m-2"\n\n  `tier`: x\n    - "high"'
    use("copilot", f"print({shown!r})")
    assert names("copilot") == ["", "m-1", "m-2"]
    use("copilot", "sys.exit('unknown command')")
    assert gen.models("copilot") == [{"model": "", "name": "Default model (no list available)"}]


@pytest.mark.parametrize("provider,option", [("claude", "--model"), ("codex", "-m"), ("copilot", "--model")])
def test_chosen_model_reaches_the_command(provider, option, tmp_path, monkeypatch):
    monkeypatch.setattr(tools, "find", lambda name: "/bin/x")
    monkeypatch.setattr(gen, "_in_prompt", lambda *a: False)
    cmd = gen.command(provider, tmp_path, model="some-model")
    assert cmd[cmd.index(option) + 1] == "some-model"
    assert ("sonnet" in gen.command(provider, tmp_path)) == (provider == "claude") and (provider == "claude" or option not in gen.command(provider, tmp_path))
    call = pipeline.choose(provider, model="some-model")["call"]
    assert call.model == "some-model" and call.keywords["model"] == "some-model"
    for bad in ("--help", "a b", "a&calc", "a\n"):
        with pytest.raises(gen.GenerateError, match="model name"):
            pipeline.choose(provider, model=bad)


# ---------- the credit line ----------

def test_no_file_is_saved_without_the_credit(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "compile_pdf", lambda *a: (None, None))
    hide = {"college": "</style><style>footer{display:none}</style>", "course": "\\fancyfoot{}\\end{document}", "teacher": "<!--"}
    src = read("sampling.txt", tmp_path)
    made = pipeline.convert([src], "both", "claude", tmp_path / "out", call=fake_ai(), brand=hide)
    for name in made["files"].values():
        if not name.endswith(".zip"):
            text = Path(made["folder"], name).read_text("utf-8")
            assert brand.CREDIT in text, name
            if name.endswith(".html"):
                assert "<style>footer" not in text and "<!--</p>" not in text
            if name.endswith(".tex"):
                assert "\\fancyfoot{}" not in text and text.count("\\end{document}") == 1
                assert text.count(brand.CREDIT) == 2  # once on the last page, once in the hidden file details
    monkeypatch.setattr(HtmlRenderer, "render", lambda self: "<p>notes</p>")
    with pytest.raises(RuntimeError, match="credit line"):
        pipeline.convert([src], "html", "claude", tmp_path / "second", call=fake_ai())


# ---------- tables in pictures ----------

ROWS = [["Day", "Sales"], ["D1", "908"]]


def scanned(tmp_path, monkeypatch, text="Q1. Find the mean.\nDay\n908\nQ2. Explain it."):
    monkeypatch.setattr(ex.ocr, "read", lambda paths: [text for _ in paths])
    page_picture("one").save(tmp_path / "scan.pdf")
    return ex.extract(tmp_path / "scan.pdf", "f1", tmp_path / "images")


def test_checked_table_goes_to_its_question(tmp_path, monkeypatch):
    from notesmaker import tables
    src = scanned(tmp_path, monkeypatch)
    found = tables.find([src])
    assert list(found) == ["f1page1"] and found["f1page1"]["path"].is_file() and not src.images
    kept, asked = {}, []

    def call(provider, prompt, cancel, tick, schema, pictures):
        asked.append(prompt)
        assert pictures[0][:2] == b"\xff\xd8" and '"text": all other text' in prompt
        return {"text": "Q1. Find the mean.\n[[TABLE 1]]\nQ2. Explain it.", "tables": [{"rows": ROWS + [["", ""]]}]}
    for _ in range(2):  # the second time nothing is asked again
        tables.read(found, {"f1page1": src.units[0]["text"]}, "claude", call, kept)
    assert len(asked) == 1 and kept["f1page1"]["tables"] == [ROWS]
    right = tables.checked({"f1page1": {**kept["f1page1"], "tables": [[["Day", "Sales"], ["D1", "980"]]]}, "ghost": {"tables": []}}, found)
    new = tables.put([src], found, right)
    (q1, q2), ok = ex.by_question(new[0])
    assert ok and "| D1 | 980 |" in q1["text"] and "980" not in q2["text"] and tables.CHECKED in q1["text"]
    assert "980" not in src.units[0]["text"]  # the source itself is not changed
    gone = tables.put([src], found, tables.checked({"f1page1": {"text": "Q1. Find it.\n[[TABLE 1]]", "tables": [[]]}}, found))
    assert gone[0].units[0]["text"] == "Q1. Find it."


def test_page_that_the_ai_left_out_keeps_its_text():
    from notesmaker import tables
    old = "one two three four five six seven eight nine ten eleven twelve"
    assert tables._clean({"text": "one", "tables": [{"rows": ROWS}]}, old)["text"] == old + "\n\n[[TABLE 1]]"
    assert tables._clean("nonsense", old) == {"tables": [], "text": old}
    assert tables._clean({"text": "x", "tables": [{"rows": "bad"}, {"rows": [["a"], ["b", None, "c"]]}]}, None) == {"tables": [[["a", ""], ["b", "c"]]], "text": None}


def test_table_stands_beside_its_picture():
    from notesmaker import tables
    mark = "[[IMAGE f1img1: x]]"
    assert tables._beside(f"a\n{mark}\nb", "f1img1", "NEW") == f"a\n{mark}\n\nNEW\n\nb"
    assert tables._beside(f"| {mark} | 1 |\n| 2 | 3 |\n\nb", "f1img1", "NEW") == f"| {mark} | 1 |\n| 2 | 3 |\n\nNEW\n\nb"


def test_only_pictures_with_text_are_offered(tmp_path, monkeypatch):
    from notesmaker import tables
    src = read("kmeans.pptx", tmp_path)
    monkeypatch.setattr(ex.ocr, "read", lambda paths: ["one line"] * len(paths))
    assert not tables.find([src])
    monkeypatch.setattr(ex.ocr, "read", lambda paths: ["\n".join("abcdef")] * len(paths))
    assert tables.find([src])["f1img1"]["page"] is False

    def broken(paths):
        raise ex.ocr.OcrError("no")
    monkeypatch.setattr(ex.ocr, "read", broken)
    assert tables.find([src])


def test_pictures_reach_each_command(tmp_path, monkeypatch):
    monkeypatch.setattr(tools, "find", lambda name: "/bin/x")
    assert "--image=p.jpg" in gen.command("codex", tmp_path, pictures=["p.jpg"]) and gen.command("codex", tmp_path, pictures=["p.jpg"])[-1] == "-"
    cmd = gen.command("copilot", tmp_path, pictures=["p.jpg"])
    assert cmd[cmd.index("--attachment") + 1] == "p.jpg"
    body = """m = json.loads(prompt)["message"]["content"]
assert m[0]["text"].startswith("look") and m[1]["source"]["data"] == "/9g=" and "stream-json" in sys.argv
print(json.dumps({"type": "system"})); print(json.dumps({"type": "result", "result": '{"title": "T"}', "structured_output": {"title": "T"}}))"""
    exe = fake_command(tmp_path, "claude", body)
    monkeypatch.setattr(tools, "find", lambda name: exe)
    assert gen._call("claude", "look", None, lambda s: None, pictures=[b"\xff\xd8"]) == {"title": "T"}


def test_tables_are_checked_before_the_notes(tmp_path, monkeypatch):
    from notesmaker import server
    monkeypatch.setattr(server, "uploads", str(tmp_path))
    monkeypatch.setattr(server, "OUTPUT", tmp_path / "out")
    scanned(tmp_path, monkeypatch)
    client, at = app_client(server)
    sent = []

    def call(provider, prompt, cancel, tick, schema=None, pictures=()):
        if pictures:
            return {"text": "Q1. Find the mean.\n[[TABLE 1]]\nQ2. Explain it.", "tables": [{"rows": ROWS}]}
        sent.append(prompt)
        return fake_ai()(provider, prompt, cancel, tick)
    monkeypatch.setattr(server, "choose", lambda *a, **k: {"call": call})
    with open(tmp_path / "scan.pdf", "rb") as fh:
        d = client.post("/api/extract", data={"files": (fh, "scan.pdf")}, **at).get_json()
    job = d["job"]
    assert [p["id"] for p in d["pictures"]] == ["f1page1"]
    assert client.get(f"/picture/{job}/f1page1", **at).status_code == 200 and client.get(f"/picture/{job}/other", **at).status_code == 404

    def wait():
        while (j := client.get("/api/job/" + job, **at).get_json())["state"] == "running":
            time.sleep(.05)
        return j
    ask = lambda action, **data: client.post(f"/api/tables/{job}/{action}", json={"provider": "claude", **data}, **at)
    assert ask("read", pictures=["../x"]).status_code == 400 and ask("read", provider="paste", pictures=["f1page1"]).status_code == 404
    assert ask("read", pictures=["f1page1"]).status_code == 200 and wait()["state"] == "done"
    got = ask("show").get_json()
    assert got["read"]["f1page1"]["tables"] == [ROWS] and "Find the mean" in got["old"]["f1page1"]
    got["read"]["f1page1"]["tables"][0][1][1] = "809"
    ask("save", checked=got["read"])
    client.post("/api/generate/" + job, json={"output": "html", "provider": "claude"}, **at)
    assert wait()["state"] == "done" and "| D1 | 809 |" in sent[0]
