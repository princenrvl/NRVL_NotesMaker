"""Write notes with a local model server or a free web API. Both use the OpenAI chat format, so no extra package is needed."""
import base64
import http.client
import json
import os
import re
import socket
import ssl
import subprocess
import threading
import time
from urllib.parse import urlsplit

from . import tools, usage
from .generate import SCHEMA, Cancelled, GenerateError, read_json

SERVICES = {
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "groq": "https://api.groq.com/openai/v1",
    "openrouter": "https://openrouter.ai/api/v1",
}
LOCAL = {"Ollama": "http://127.0.0.1:11434/v1", "LM Studio": "http://127.0.0.1:1234/v1", "llama-server": "http://127.0.0.1:8080/v1"}
LOOPBACK = ("127.0.0.1", "localhost", "::1")
TIMEOUT = 60 * 60       # a local model can need many minutes for one part
CONTEXT = 24576         # tokens; Ollama's own default is too small and cuts the source without a message
NOT_CHAT = re.compile(r"embed|image|imagen|veo|tts|audio|whisper|orpheus|guard|live|aqa|lyria|rerank|phonon", re.I)
BLIND = " This model may not be able to see pictures. Choose another model, or type the tables yourself."
NO_LOCAL = ("No local model was found. Start Ollama, LM Studio or llama-server with a model loaded, then select Find models. "
            "The README explains the setup.")


def _context():
    context = ssl.create_default_context()
    if os.path.exists("/etc/ssl/cert.pem"):  # Python from python.org has no certificates until a setup step is run
        context.load_verify_locations("/etc/ssl/cert.pem")
    return context


def _open(base, path, key="", body=None, timeout=15, hold=None):
    """Return the response. `hold` receives the socket so that another thread can stop the request."""
    try:
        at = urlsplit(base)
        host, port = at.hostname, at.port
    except ValueError:
        at = host = None
    if not host or at.scheme not in ("http", "https"):
        raise GenerateError("The API address must start with https://")
    if at.scheme == "http" and host not in LOOPBACK:
        raise GenerateError("The API address must start with https://, so that your key and files are not sent unprotected.")
    headers = {"Content-Type": "application/json", "User-Agent": "NRVL_NotesMaker"}
    if key:
        if not re.fullmatch(r"[!-~]+", key):
            raise GenerateError("The API key contains a space or an unusual character. Copy it again.")
        headers["Authorization"] = f"Bearer {key}"
    try:
        if at.scheme == "https":
            conn = http.client.HTTPSConnection(host, port, timeout=15, context=_context())
        else:
            conn = http.client.HTTPConnection(host, port, timeout=15)
        conn.connect()
        conn.sock.settimeout(timeout)
        if hold is not None:
            hold.append(conn.sock)
        conn.request("POST" if body else "GET", at.path.rstrip("/") + path, json.dumps(body).encode() if body else None, headers)
        return conn.getresponse()  # redirects are not followed, so the key only goes to the address the user chose
    except (OSError, http.client.HTTPException) as exc:
        raise GenerateError(f"Could not reach {host}. Check the internet connection, or that the local model server is running. ({exc})") from None


def _explain(name, status, text, key):
    text = text.replace(key, "[key]") if key else text
    try:
        data = json.loads(text)
        data = data[0] if isinstance(data, list) else data
        text = data["error"]["message"] if isinstance(data["error"], dict) else str(data["error"])
    except (ValueError, KeyError, TypeError, IndexError):
        pass
    if status in (401, 403) or re.search(r"api.?key|authorization header", text, re.I):
        return f"{name} did not accept the API key. Check that you copied all of it. ({text[:200]})"
    if status == 429:
        return f"{name} says its limit was reached. Wait, or choose another model or AI provider. ({text[:300]})"
    if status == 413 or re.search(r"context (length|size|window)|too (large|long)", text, re.I):
        return f"The text is too long for this model. Choose a model with a larger context, or raise the context length to {CONTEXT} in your model server. ({text[:200]})"
    return f"{name} reported an error ({status}): {text[:400] or 'no details were given'}"


def models(service, key=""):
    """Model names that can write text. OpenRouter also lists paid models, so only its free ones are returned."""
    res = _open(SERVICES.get(service, service), "/models", key)
    text = res.read(20_000_000).decode("utf-8", "replace")
    if res.status != 200:
        raise GenerateError(_explain(service, res.status, text, key))
    try:
        names = [m["id"] for m in json.loads(text)["data"]]
    except (ValueError, KeyError, TypeError):
        raise GenerateError("This address did not return a list of models. Check the address.") from None
    return sorted(n for n in names if not NOT_CHAT.search(n) and (service != "openrouter" or n.endswith(":free")))


def _start_lm_studio():
    """LM Studio (also named Bionic) keeps its server off until it is asked. Only this computer can reach the server."""
    exe = tools.find("lms")
    try:
        return bool(exe) and subprocess.run([exe, "server", "start", "--port", str(urlsplit(LOCAL["LM Studio"]).port), "--bind", "127.0.0.1"],
                                            stdin=subprocess.DEVNULL, capture_output=True, timeout=40, **tools.QUIET).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def local_models():
    """[{server, address, model}] for every known model server on this computer. Starts LM Studio's server when nothing else answers."""
    return _running_models() or (_running_models() if _start_lm_studio() else [])


def _running_models():
    found = []
    for server, address in LOCAL.items():
        try:
            found += [{"server": server, "address": address, "model": m} for m in models(address)
                      if not m.endswith("cloud")]  # Ollama lists its online models too; those would leave this computer
        except (GenerateError, OSError, http.client.HTTPException):
            continue  # not running, or another program uses this port
    return found


def _is_ollama(base):
    try:
        return "version" in json.loads(_open(base.removesuffix("/v1"), "/api/version").read(10_000))
    except (GenerateError, OSError, ValueError, TypeError, http.client.HTTPException):
        return False


def _read(res):
    """Join a streamed answer. Returns (text, reason it ended, what it used)."""
    out, reason, used = [], None, {}
    for line in res:
        line = line.decode("utf-8", "replace").strip().removeprefix("data:").strip()
        if not line.startswith("{"):
            continue
        data = json.loads(line)
        if data.get("error"):
            raise GenerateError("The model server stopped with an error: " + json.dumps(data["error"], ensure_ascii=False)[:400])
        used = usage.web(data) or used  # some services repeat a growing count, so only the last one is right
        choice = (data.get("choices") or [{}])[0]
        piece = data.get("message") or choice.get("delta") or choice.get("message") or {}
        out.append(piece.get("content") or "")
        reason = data.get("done_reason") or choice.get("finish_reason") or reason
    return "".join(out), reason, used


def _notes(text, reason):
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    if reason == "length":
        raise GenerateError(f"The model returned an incomplete answer because it ran out of space. Set its context length to {CONTEXT} or more, or choose a larger model.")
    return read_json(text)


def writer(service, model, key="", note=None):
    """Return a function that generate() uses in place of the claude or codex command."""
    base = SERVICES.get(service, service)
    if not model:
        raise GenerateError("Choose a model first.")
    ollama = urlsplit(base).hostname in LOOPBACK and _is_ollama(base)
    name = service if service in SERVICES else urlsplit(base).hostname

    def bodies(prompt, shape, pictures):
        said = {"role": "user", "content": prompt}
        if pictures:
            data = [base64.b64encode(p).decode("ascii") for p in pictures]
            said = {**said, "images": data} if ollama else {"role": "user", "content": [
                {"type": "text", "text": prompt}, *({"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + d}} for d in data)]}
        body = {"model": model, "stream": True, "messages": [said]}
        if ollama:
            return [{**body, "format": shape, "options": {"num_ctx": CONTEXT}}]
        # Not every model supports a schema. The next form is tried only when the server refuses the one before.
        schema = {"type": "json_schema", "json_schema": {"name": "notes", "strict": True, "schema": shape}}
        plain, body = body, {**body, "stream_options": {"include_usage": True}}
        tries = [{**body, "response_format": schema}, {**body, "response_format": {"type": "json_object"}}, body, plain]
        if urlsplit(base).hostname in LOOPBACK:  # a small model can use its whole context on thinking before it writes
            tries.insert(0, {**tries[0], "reasoning_effort": "none"})
        return tries

    def call(provider, prompt, cancel, tick, shape=SCHEMA, pictures=()):
        start = time.monotonic()
        prompt += "\nReply with one JSON object only, in this JSON Schema:\n" + json.dumps(shape)
        tries, waits, sock, box = bodies(prompt, shape, pictures), 2, [], {}

        def wait(until):
            while not until():
                if cancel and cancel.is_set():
                    raise Cancelled()
                if time.monotonic() - start > TIMEOUT:
                    raise GenerateError(f"The model took longer than {TIMEOUT // 60} minutes on one part, so it was stopped. Choose a smaller or faster model.")
                tick(int(time.monotonic() - start))
                time.sleep(0.2)

        def work(body):
            try:
                at = (base.removesuffix("/v1"), "/api/chat") if ollama else (base, "/chat/completions")
                res = _open(*at, key, body, TIMEOUT, sock)
                if res.status != 200:
                    box["bad"] = res.status, res.read(100_000).decode("utf-8", "replace"), res.headers.get("Retry-After", "")
                else:
                    box["answer"] = _read(res)
            except GenerateError as exc:
                box["error"] = exc
            except (OSError, ValueError, AttributeError, TypeError, http.client.HTTPException) as exc:
                box["error"] = GenerateError(f"The connection to {name} broke while it was writing. Try again. ({type(exc).__name__})")

        while True:
            box.clear()
            sock.clear()
            thread = threading.Thread(target=work, args=(tries[0],), daemon=True)
            thread.start()
            try:
                wait(lambda: not thread.is_alive())
            finally:
                if thread.is_alive() and sock:
                    try:
                        sock[0].shutdown(socket.SHUT_RDWR)  # also makes a local server stop writing
                    except OSError:
                        pass
            if "error" in box:
                raise box["error"]
            if "answer" in box:
                text, reason, used = box["answer"]
                if note:
                    note(model=model, seconds=time.monotonic() - start, **used)
                return _notes(text, reason)
            status, text, after = box["bad"]
            message = _explain(name, status, text, key)
            if status in (429, 503) and waits:  # free plans limit requests per minute
                waits -= 1
                ready = time.monotonic() + min(float(after) if re.fullmatch(r"\d+(\.\d+)?", after) else 30, 90)
                wait(lambda: time.monotonic() > ready)
            elif status in (400, 422) and len(tries) > 1 and "API key" not in message:
                tries.pop(0)
            else:
                raise GenerateError(message + (BLIND if pictures and status in (400, 404, 415, 422, 500) else ""))
    call.model = f"{base} {model}"
    return call
