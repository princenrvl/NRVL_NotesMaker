"""Try the installed Windows app the way a person uses it: open, check the window, make notes with a stand-in for Copilot, quit.
Usage: python win/try_installed.py path\\to\\NRVL_NotesMaker.exe folder_for_the_screenshot path\\to\\NRVL_NotesMaker-Setup.exe"""
import atexit
import hashlib
import http.cookiejar
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

exe, shots = sys.argv[1], Path(sys.argv[2])
shots.mkdir(parents=True, exist_ok=True)
data = Path(os.environ["LOCALAPPDATA"], "NRVL_NotesMaker")
answer = {"title": "Café notes", "sections": [{"title": "Plants", "source_ids": ["f1u1"], "blocks": [
    {"type": "paragraph", "origin": "source", "text": "Plants turn light, water and carbon dioxide into glucose and oxygen: naïve é."},
    {"type": "equation", "origin": "source", "latex": r"\frac{1}{2}"}]}]}
fake = Path(tempfile.mkdtemp())
(fake / "answer.json").write_text(json.dumps(answer), encoding="utf-8")
(fake / "copilot.cmd").write_text('@findstr /C:"SOURCE BEGINS" >nul || exit /b 3\r\n@type "%~dp0answer.json"\r\n')
# After a failed check the open app would keep the build step waiting, and its log would be lost.
atexit.register(subprocess.run, ["taskkill", "/F", "/T", "/IM", Path(exe).name], capture_output=True)
app = subprocess.Popen([exe], env={**os.environ, "PATH": f"{fake};{os.environ['PATH']}"})
note = data / "address"
for _ in range(60):
    if note.is_file() and note.read_text():
        break
    time.sleep(1)
url = note.read_text()
base = url.split("/?")[0]
web = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
get = lambda path, body=None, kind="application/json": web.open(urllib.request.Request(base + path, body, {"Content-Type": kind} if body is not None else {}), timeout=60).read()
web.open(url, timeout=10).read()
status = json.loads(get("/api/status"))
print("status", status)
assert status["pandoc"] and status["copilot"]
time.sleep(12)
windows = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-Process msedge -ErrorAction SilentlyContinue | Where-Object MainWindowTitle | ForEach-Object MainWindowTitle"], capture_output=True, text=True).stdout
print("windows:", windows)
from PIL import ImageGrab
ImageGrab.grab().save(shots / "window.png")
assert "NRVL_NotesMaker" in windows, "the app window did not open"
mark = "xBOUNDARYx"
text = "# Plants\n\nPlants turn light, water and carbon dioxide into glucose and oxygen: naïve é.\n"
form = f'--{mark}\r\nContent-Disposition: form-data; name="files"; filename="é plants.md"\r\n\r\n{text}\r\n--{mark}--\r\n'.encode()
job = json.loads(get("/api/extract", form, f"multipart/form-data; boundary={mark}"))
assert job["calls"] == 1, job
get("/api/generate/" + job["job"], json.dumps({"output": "both", "provider": "copilot"}).encode())
for _ in range(90):
    state = json.loads(get("/api/job/" + job["job"]))
    if state["state"] != "running":
        break
    time.sleep(1)
assert state["state"] == "done", state["message"]
folder = Path(state["result"]["folder"])
print("saved in", folder.parent.name, sorted(p.name for p in folder.iterdir()), state["result"]["warnings"])
page = (folder / "notes-teacher.html").read_text(encoding="utf-8")
assert "naïve é" in page and "<math" in page
get("/api/quit", b"")
assert app.wait(30) == 0
time.sleep(2)
assert not note.exists()

# The update: the same steps as "Update now", with this installer in place of a download.
sys.path.insert(0, str(Path(__file__).parent.parent))
from notesmaker import update
setup = Path(sys.argv[3]).resolve()
(Path(exe).parent / "_internal" / "left over.txt").write_text("from the old version")
update.install({"latest": "", "file": {"url": setup.as_uri(), "size": setup.stat().st_size, "sha256": hashlib.sha256(setup.read_bytes()).hexdigest()}},
               data / "update", lambda *a: None, threading.Event())
update.finish()
for _ in range(120):
    if note.is_file() and note.read_text():
        break
    time.sleep(1)
url = note.read_text()
base = url.split("/?")[0]
web.open(url, timeout=10).read()
assert json.loads(get("/api/status"))["pandoc"] and not (Path(exe).parent / "_internal" / "left over.txt").exists()
print("the update opened the app again")
get("/api/quit", b"")
time.sleep(5)
assert not note.exists()
print("log:", (data / "log.txt").read_text(encoding="utf-8")[-1500:])
print("ALL OK")
