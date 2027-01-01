"""Local GUI server. Listens on 127.0.0.1 only and needs the per-launch key in the opening address."""
import atexit
import hmac
import os
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

from flask import Flask, abort, jsonify, make_response, redirect, request, send_file
from werkzeug.serving import make_server

from . import brand, paste, signin, tables, tools, update, web_ai
from .extract import ExtractError
from .generate import Cancelled, GenerateError, make_chunks, models
from .pipeline import OUTPUTS, PROVIDERS, change, choose, convert, extract_all, library, load_notes, make_extra, reopen, zip_all
from .usage import Usage

ROOT = Path(__file__).resolve().parent.parent
WORK, OUTPUT = ROOT / ".work", ROOT / "output"
if getattr(sys, "frozen", False):  # the installed app must not write into itself
    WORK, OUTPUT = tools.DATA, tools.documents() / "NRVL_NotesMaker"
WINDOW = "NOTESMAKER_WINDOW" in os.environ  # started by the Mac app, which shows the page itself
KEY = secrets.token_urlsafe(24)
COOKIE = "notesmaker_key"
app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 500 * 1024 * 1024
jobs, lock, updater, login = {}, threading.Lock(), update.Update(), signin.SignIn()
written = {}  # parts the AI finished, kept only while the app runs
uploads = None  # temporary folder, set in main()
seen = time.monotonic()  # when the page last asked for something


@app.before_request
def guard():
    # The Host check blocks DNS rebinding; the strict cookie blocks other websites.
    if request.host.split(":")[0] != "127.0.0.1":
        abort(403)
    if request.path == "/ping" or (request.path == "/" and hmac.compare_digest(request.args.get("key", ""), KEY)):
        return None
    if not hmac.compare_digest(request.cookies.get(COOKIE, ""), KEY):
        return "Open NRVL_NotesMaker again from the app icon. This page belongs to an earlier session.", 403


@app.after_request
def headers(res):
    res.headers["X-Content-Type-Options"] = "nosniff"
    res.headers["Cache-Control"] = "no-store"
    res.headers["Referrer-Policy"] = "no-referrer"
    return res


@app.errorhandler(413)
def too_big(_):
    return jsonify(error="These files are larger than 500 MB together. Add fewer files."), 413


@app.get("/ping")
def ping():
    global seen
    seen = time.monotonic()
    return "nrvl-notesmaker"


@app.get("/")
def home():
    if "key" in request.args:
        res = make_response(redirect("/"))
        res.set_cookie(COOKIE, KEY, httponly=True, samesite="Strict")
        return res
    return (Path(__file__).parent / "web" / "app.html").read_text("utf-8").replace("@VERSION@", tools.VERSION)


@app.get("/icon.svg")
def icon():
    return send_file(ROOT / "assets" / "icon.svg")


@app.route("/api/brand", methods=["GET", "POST"])
def api_brand():
    if request.method == "POST":
        try:
            brand.save(request.form, request.files.get("logo"), "remove" in request.form)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
    return jsonify(**brand.load(), logo=bool(brand.logo()))


@app.get("/brand-logo")
def brand_logo():
    return send_file(brand.logo() or abort(404))


@app.get("/api/status")
def status():
    return jsonify({n: bool(tools.find(n)) for n in ("claude", "codex", "copilot", "pandoc", "pdflatex")})


@app.route("/api/signin/<provider>", methods=["GET", "POST"])
def api_signin(provider):
    """GET tells whether the command is signed in. POST opens the provider's sign-in page in the browser."""
    if provider not in signin.COMMANDS:
        abort(404)
    if request.method == "POST":
        try:
            login.start(provider)
        except GenerateError as exc:
            return jsonify(error=str(exc)), 400
        return jsonify(ok=True)
    return jsonify(login.state(provider))


@app.route("/api/update", methods=["GET", "POST"])
def api_update():
    """GET looks for a newer version. POST installs the one that GET found, then the app closes and opens again."""
    try:
        if request.method == "GET":
            return jsonify(updater.check())
        if any(j["state"] == "running" for j in list(jobs.values())):
            return jsonify(error="Notes are being made. Update when they are ready."), 409
        updater.start(WORK / "update", lambda: signal.raise_signal(signal.SIGTERM))
        return jsonify(ok=True)
    except GenerateError as exc:
        return jsonify(error=str(exc)), 503


@app.get("/api/update/state")
def api_update_state():
    return jsonify(updater.state)


@app.post("/api/update/cancel")
def api_update_cancel():
    updater.cancel.set()
    return jsonify(ok=True)


@app.get("/api/library")
def api_library():
    return jsonify(notes=library(OUTPUT), folder=str(OUTPUT))


@app.post("/api/open")
def api_open():
    name = str(request.get_json(force=True).get("name"))
    if name not in [n["name"] for n in library(OUTPUT)]:  # only a folder from the list, never a path
        return jsonify(error="These notes were moved or deleted."), 404
    try:
        result = reopen(OUTPUT / name)
    except (GenerateError, KeyError, TypeError) as exc:
        return jsonify(error=str(exc) if isinstance(exc, GenerateError) else "These notes were changed outside the app, so they cannot be opened."), 400
    jid = secrets.token_hex(8)
    jobs[jid] = new_job([], result)
    return jsonify(**result, job=jid)


def new_job(sources, result=None):
    return {"sources": sources, "state": "ready", "message": "", "fraction": 0, "cancel": threading.Event(), "result": result, "began": None, "built": None, "ended": None, "usage": Usage(), "desk": None, "pictures": {}, "read": {}, "checked": {}}


def get_job(jid):
    return jobs.get(jid) or abort(404)


@app.post("/api/extract")
def api_extract():
    jid = secrets.token_hex(8)
    folder = Path(uploads, jid)
    folder.mkdir()
    files = []
    for n, f in enumerate(request.files.getlist("files")):
        path = folder / f"upload{n}"  # never use the sent name as a path
        f.save(path)
        files.append((path, Path(f.filename or "file").name))
    if not files:
        return jsonify(error="Choose at least one file."), 400
    sources, errors = extract_all(files, folder / "images")
    jobs[jid] = {**new_job(sources), "pictures": tables.find(sources)}
    return jsonify(job=jid, errors=errors, pictures=[{"id": i, "label": p["label"], "page": p["page"]} for i, p in jobs[jid]["pictures"].items()], calls=len(make_chunks(units := [u for s in sources for u in s.units])), pastes=len(make_chunks(units, paste.ROOM)), files=[
        {"name": s.name, "parts": len(s.units), "images": len(s.images), "notes": sum(bool(u["notes"]) for u in s.units), "warnings": s.warnings} for s in sources])


@app.post("/api/models")
def api_models():
    data = request.get_json(force=True)
    try:
        if data.get("provider") in ("claude", "codex", "copilot"):
            return jsonify(models=models(data["provider"]))
        if data.get("provider") == "local":
            return jsonify(models=web_ai.local_models())
        return jsonify(models=[{"model": m} for m in web_ai.models(str(data.get("service") or ""), str(data.get("key") or ""))])
    except GenerateError as exc:
        return jsonify(error=str(exc)), 400


@app.get("/picture/<jid>/<iid>")
def api_picture(jid, iid):
    return send_file((get_job(jid)["pictures"].get(iid) or abort(404))["path"])


@app.post("/api/tables/<jid>/<action>")
def api_tables(jid, action):
    """read: the AI reads the chosen pictures. show: what was read so far. save: what the user confirmed."""
    job, data = get_job(jid), request.get_json(force=True)
    provider, extra = data.get("provider"), chosen(data)
    if action == "save":
        job["checked"] = tables.checked(data.get("checked"), job["pictures"])
        return jsonify(ok=True)
    if action not in ("read", "show") or provider not in PROVIDERS or (action, provider) == ("read", "paste"):
        abort(404)
    texts = {u["id"]: u["text"] for s in job["sources"] for u in s.units}
    old = {i: texts[p["unit"]] for i, p in job["pictures"].items() if p["page"]}
    kept = job["read"].setdefault((provider, *extra[:2]), {})
    if action == "show":
        return jsonify(read=kept, old=old)
    asked = {i: p for i, p in job["pictures"].items() if i in (data.get("pictures") or [])}
    if not asked:
        return jsonify(error="Choose at least one picture."), 400

    def make(say):
        tables.read(asked, old, PROVIDERS[provider], engine(job, provider, extra)["call"], kept, say, job["cancel"])
        return job["result"]
    return start(job, make)


@app.post("/api/generate/<jid>")
def api_generate(jid):
    job, data = get_job(jid), request.get_json(force=True)
    output, provider = data.get("output"), data.get("provider")
    if output not in OUTPUTS or provider not in PROVIDERS:
        return jsonify(error="Choose an output type and an AI provider."), 400
    if not job["sources"]:
        return jsonify(error="None of these files can be used."), 400
    extra = chosen(data)
    return start(job, lambda say: convert(tables.put(job["sources"], job["pictures"], job["checked"]), output, provider, OUTPUT, say, job["cancel"], brand=brand.load(), logo=brand.logo(), images=data.get("images") is True, solve=data.get("solve") is True, written=written, **engine(job, provider, extra)))


def chosen(data):
    return [str(data.get(k) or "") for k in ("service", "model", "key")]  # the key is never logged or saved


def engine(job, provider, extra):
    """The AI call for one run. It counts into job["usage"]."""
    if provider == "paste":
        job["desk"] = paste.Desk(job["usage"].add)
        return {"call": job["desk"].call}
    return choose(provider, *extra, note=job["usage"].add)


def start(job, make):
    """Run make(progress) in the background. Its result replaces the job's result; after a failure the old one stays."""
    with lock:
        if job["state"] == "running":
            return jsonify(error="These notes are already being made."), 409
        job.update(state="running", message="Starting", fraction=0, cancel=threading.Event(), began=time.monotonic(), built=None, ended=None, usage=Usage(), desk=None)

    def say(message, fraction):
        if message == "Building the files":  # every AI answer has arrived
            job["built"] = time.monotonic()
        job.update(message=message, fraction=fraction)

    def work():
        try:
            result = make(say)
            job.update(ended=time.monotonic(), state="done", message="Done", fraction=1, result=result)
        except Cancelled:
            job.update(state="cancelled", message="Cancelled. Nothing was changed.")
        except (GenerateError, ExtractError) as exc:
            job.update(state="error", message=str(exc))
        except Exception as exc:
            app.logger.exception("conversion failed")
            job.update(state="error", message=f"Something went wrong while building the notes ({type(exc).__name__}: {exc}).")
        finally:
            job["ended"] = job["ended"] or time.monotonic()
    threading.Thread(target=work, daemon=True).start()
    return jsonify(ok=True)


@app.get("/api/notes/<jid>")
def api_notes(jid):
    result = get_job(jid)["result"] or abort(404)
    try:
        doc = load_notes(result["folder"])
    except GenerateError as exc:
        return jsonify(error=str(exc)), 400
    return jsonify(title=doc["title"], undo=bool(result.get("undo")), sections=[
        {"index": i, "title": s["title"], "blocks": s["blocks"], "notes": len(s["notes"]), "redo": bool(s.get("source_ids"))} for i, s in enumerate(doc["sections"])])


@app.post("/api/change/<jid>/<action>")
def api_change(jid, action):
    job, data = get_job(jid), request.get_json(force=True)
    result, provider = job["result"] or abort(404), data.get("provider") or "claude"
    if action not in ("save", "redo", "undo") or provider not in PROVIDERS:
        abort(404)
    extra = chosen(data)
    return start(job, lambda say: change(result, action, data, provider, say, job["cancel"], brand.load(), brand.logo(),
                                         **(engine(job, provider, extra) if action == "redo" else {})))


@app.post("/api/make/<jid>/<kind>")
def api_make(jid, kind):
    job, data = get_job(jid), request.get_json(force=True)
    result, provider = job["result"] or abort(404), data.get("provider") or "claude"
    if kind not in ("paper", "notebook") or provider not in PROVIDERS:
        abort(404)
    extra = chosen(data)
    return start(job, lambda say: make_extra(result, kind, data, provider, say, job["cancel"], **engine(job, provider, extra)))


@app.get("/api/job/<jid>")
def api_job(jid):
    job = get_job(jid)
    now = job["ended"] or time.monotonic()
    ai = (job["built"] or now) - job["began"] if job["began"] else 0
    return jsonify(**{k: job[k] for k in ("state", "message", "fraction", "result")}, seconds={"ai": ai, "files": now - job["built"] if job["built"] else 0},
                   usage=job["usage"].total(), paste=job["desk"] and job["desk"].show())


@app.post("/api/paste/<jid>/<action>")
def api_paste(jid, action):
    desk, data = get_job(jid)["desk"] or abort(404), request.get_json(force=True)
    if action == "answer":
        try:
            return jsonify(state=desk.give(data.get("id"), str(data.get("text") or "")))
        except GenerateError as exc:
            return jsonify(error=str(exc)), 400
    if action not in ("restart", "skip"):
        abort(404)
    getattr(desk, action)()
    return jsonify(ok=True)


@app.post("/api/copilot")
def api_copilot():
    paste.open_copilot()
    return jsonify(ok=True)


@app.post("/api/cancel/<jid>")
def api_cancel(jid):
    get_job(jid)["cancel"].set()
    return jsonify(ok=True)


@app.get("/file/<jid>/<name>")
def api_file(jid, name):
    result = get_job(jid)["result"] or abort(404)
    folder = Path(result["folder"])
    if name == "all":
        return send_file(zip_all(folder), as_attachment=True, download_name=f"{folder.name}.zip")
    if name not in result["files"]:
        abort(404)
    path = folder / result["files"][name]
    if not path.is_file():
        return "This file was moved or deleted from the output folder.", 404
    kind = {".tex": "text/plain; charset=utf-8"}.get(path.suffix)
    return send_file(path, mimetype=kind, as_attachment="download" in request.args, download_name=path.name)


@app.post("/api/quit")
def api_quit():
    threading.Timer(0.3, signal.raise_signal, [signal.SIGTERM]).start()
    return jsonify(ok=True)


def open_browser(url):
    if WINDOW or os.environ.get("NOTESMAKER_NO_OPEN"):
        print(url, flush=True)
    elif tools.WINDOWS:
        edge = tools.find("msedge")
        if edge:  # part of Windows; --app gives a window of its own, without tabs or an address bar
            return subprocess.Popen([edge, f"--app={url}", f"--user-data-dir={WORK / 'window'}", "--window-size=1280,900", "--no-first-run",
                                     "--no-default-browser-check", "--disable-background-mode", "--hide-crash-restore-bubble"])
        webbrowser.open(url)
    else:
        subprocess.run(["/usr/bin/open", url], check=False)


def main():
    global uploads
    WORK.mkdir(parents=True, exist_ok=True)
    note = WORK / "address"
    try:  # already running: show that window again
        url = "" if WINDOW else note.read_text()
        with urllib.request.urlopen(url.split("/?")[0] + "/ping", timeout=2) as r:
            if r.read() == b"nrvl-notesmaker":
                open_browser(url)
                return
    except (OSError, ValueError):
        pass
    shutil.rmtree(WORK / "update", ignore_errors=True)  # what the last update left, with the version before it
    uploads = tempfile.mkdtemp(prefix="uploads-", dir=WORK)
    server = make_server("127.0.0.1", int(os.environ.get("NOTESMAKER_PORT", 0)), app, threaded=True)
    url = f"http://127.0.0.1:{server.server_port}/?key={KEY}"
    fd = os.open(note, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(url)

    window = None

    def clean():
        if window and window.poll() is None:
            window.terminate()
        login.stop()
        for job in jobs.values():
            job["cancel"].set()
        shutil.rmtree(uploads, ignore_errors=True)
        note.unlink(missing_ok=True)
    atexit.register(update.finish)  # runs after clean(), as the last thing
    atexit.register(clean)

    def stop(*_):
        for job in jobs.values():
            job["cancel"].set()
        threading.Timer(1.0, server.shutdown).start()  # lets a running AI command be stopped first
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    if WINDOW:
        def follow():
            # Ends when the app window is gone, even after a crash. Not sys.stdin: its lock would crash Python on Quit.
            while os.read(0, 4096):
                pass
            os.kill(os.getpid(), signal.SIGTERM)
        threading.Thread(target=follow, daemon=True).start()
    window = open_browser(url)
    if window:
        def watch():
            # Edge can hand its window over to another process, and it slows down a hidden page, so only a long silence means that the page is closed.
            window.wait()
            while time.monotonic() - seen < 150 or any(j["state"] == "running" and not (j["desk"] and j["desk"].show()) for j in list(jobs.values())):
                time.sleep(1)
            signal.raise_signal(signal.SIGTERM)
        threading.Thread(target=watch, daemon=True).start()
    print("NRVL_NotesMaker is running. Use Quit in the app, or press Ctrl+C here.", file=sys.stderr)
    server.serve_forever()


if __name__ == "__main__":
    main()
