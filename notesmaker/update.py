"""Find a newer version on GitHub, and replace the installed app with it when the user asks for that."""
import hashlib
import http.client
import json
import os
import platform
import plistlib
import re
import shutil
import socket
import subprocess
import sys
import threading
import urllib.request
from pathlib import Path

from . import tools
from .generate import Cancelled, GenerateError
from .web_ai import _context, _open

API, REPO = "https://api.github.com", "/repos/princenrvl/NRVL_NotesMaker/releases?per_page=30"
PAGE = "https://github.com/princenrvl/NRVL_NotesMaker/releases/latest"
FILES = "https://github.com/princenrvl/NRVL_NotesMaker/releases/download/"
INSTALLER = "NRVL_NotesMaker-Setup.exe" if tools.WINDOWS else "NRVL_NotesMaker.dmg"
LARGEST = 1_000_000_000
INSTALLED = getattr(sys, "frozen", False)

last = None  # the command that finishes the update, started when this program ends


def number(version):
    return [int(n) for n in re.fullmatch(r"\d+(?:\.\d+)*", version)[0].split(".")]


def changes(body):
    """The "New in ..." part of the release notes; the rest is about installing by hand."""
    body = body.replace("\r", "")
    part = re.search(r"^\*\*New in [^\n]*(?:\n(?!\*\*)[^\n]*)*", body, re.M)
    return re.sub(r"^\*\*New in [^*]*\*\*:?\s*", "", part[0] if part else body[:3000]).strip()


def look():
    """{latest, newer, news: [{version, text}], url, file: {url, size, sha256} or None}. Only the request itself is sent."""
    try:
        res = _open(API, REPO)
        if res.status != 200:
            raise ValueError(res.status)
        found = [r for r in json.loads(res.read(5_000_000)) if not r["draft"] and not r["prerelease"] and re.fullmatch(r"v\d+(\.\d+)*", r["tag_name"])]
        found.sort(key=lambda r: number(r["tag_name"][1:]), reverse=True)
        newer = [r for r in found if number(r["tag_name"][1:]) > number(tools.VERSION)]
        file = next((a for a in found[0]["assets"] if a["name"] == INSTALLER), {})
        sha = re.fullmatch(r"sha256:([0-9a-f]{64})", file.get("digest") or "")
        safe = INSTALLED and sha and file["browser_download_url"].startswith(FILES) and 0 < file["size"] < LARGEST
        return {"latest": found[0]["tag_name"][1:], "newer": bool(newer), "url": PAGE,
                "news": [{"version": r["tag_name"][1:], "text": changes(r["body"] or "")} for r in newer],
                "file": {"url": file["browser_download_url"], "size": file["size"], "sha256": sha[1]} if safe else None}
    except (GenerateError, OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, http.client.HTTPException):
        raise GenerateError("Could not check for a new version.") from None


class _EveryAddress(http.client.HTTPSConnection):
    """GitHub's downloads have four addresses. Some networks block one of them only after connecting, and then Python does not try the others."""

    def connect(self):
        if self._tunnel_host:  # through a proxy
            return super().connect()
        error = None
        for at in dict.fromkeys(a[4][0] for a in socket.getaddrinfo(self.host, self.port, type=socket.SOCK_STREAM)):
            sock = None
            try:
                sock = socket.create_connection((at, self.port), self.timeout)
                self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
                return
            except OSError as exc:
                error = exc
                if sock:
                    sock.close()
        raise error


class _Https(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_EveryAddress, req, context=self._context)


def download(file, path, say, cancel):
    """Save the installer, and keep it only when it is exactly the file that the release names."""
    digest, done = hashlib.sha256(), 0
    try:
        with urllib.request.build_opener(_Https(context=_context())).open(file["url"], timeout=30) as res, open(path, "wb") as out:
            while block := res.read(1 << 18):
                if cancel.is_set():
                    raise Cancelled()
                done += len(block)
                if done > file["size"]:
                    break
                out.write(block)
                digest.update(block)
                say("Downloading", done / file["size"])
    except (OSError, http.client.HTTPException) as exc:
        raise GenerateError(f"The download stopped. Check the internet connection and try again. ({exc})") from None
    if done != file["size"] or digest.hexdigest() != file["sha256"]:
        path.unlink(missing_ok=True)
        raise GenerateError("The downloaded file is incomplete or was changed, so it was not installed. Try again.")


def install(info, folder, say, cancel):
    """Get everything ready. The app must end after this; finish() then does the last step. Until then, the old version stays usable."""
    global last
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    path = folder / INSTALLER
    download(info["file"], path, say, cancel)
    say("Checking the new version", 1)
    if tools.WINDOWS:  # the installer waits for nothing, shows its progress, and opens the new version (win/installer.iss)
        ready = [str(path), "/SILENT", "/NORESTART", "/CURRENTUSER", "/UPDATE=1"]
    else:
        app = Path(sys.executable).parents[3]
        new = unpack(path, folder, info["latest"])
        if cancel.is_set():
            raise Cancelled()
        swap(app, new, folder / "old.app")
        ready = ["/bin/sh", "-c", 'n=0; while kill -0 "$1" 2>/dev/null && [ $n -lt 300 ]; do sleep 0.2; n=$((n+1)); done; exec /usr/bin/open "$2"', "sh", str(os.getppid()), str(app)]
    last = ready


def _run(*command):
    res = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=180)
    if res.returncode:
        raise GenerateError(f"The new version did not pass its check, so it was not installed. ({Path(command[0]).name}: {res.stderr.strip()[-200:]})")


def unpack(dmg, folder, version):
    """Copy the app out of the disk image, and check that it is whole, is the promised version and runs on this Mac."""
    disk, new = folder / "disk", folder / "NRVL_NotesMaker.app"
    disk.mkdir()
    try:
        _run("/usr/bin/hdiutil", "attach", "-quiet", "-nobrowse", "-readonly", "-mountpoint", str(disk), str(dmg))
        try:
            _run("/usr/bin/ditto", str(disk / new.name), str(new))
        finally:
            subprocess.run(["/usr/bin/hdiutil", "detach", "-quiet", "-force", str(disk)], capture_output=True, timeout=60)
        _run("/usr/bin/codesign", "--verify", "--deep", "--strict", str(new))
        about = plistlib.loads((new / "Contents/Info.plist").read_bytes())
        if (about["CFBundleIdentifier"], about["CFBundleShortVersionString"]) != ("com.nrvl.notesmaker", version):
            raise GenerateError("The downloaded app is not the expected version, so it was not installed.")
        if number(about["LSMinimumSystemVersion"]) > number(platform.mac_ver()[0]):
            raise GenerateError(f"Version {version} needs macOS {about['LSMinimumSystemVersion']} or newer. You can keep using this version.")
        _run(str(new / "Contents/Resources/server/server"), "--help")
    except (OSError, KeyError, ValueError, TypeError, subprocess.TimeoutExpired) as exc:
        raise GenerateError(f"The new version could not be prepared, so it was not installed. ({exc})") from None
    return new


def swap(app, new, old):
    """Put the new app in the place of the old one, or change nothing."""
    # shortcut: works only when the app is on the same disk as the home folder; copy to a folder beside the app if people need more
    try:
        if app.suffix != ".app":
            raise OSError("the app was not found")
        os.rename(app, old)
        try:
            os.rename(new, app)
        except OSError:
            os.rename(old, app)
            raise
    except OSError as exc:
        raise GenerateError("macOS did not let the app replace itself. Check that NRVL_NotesMaker is in Applications and that you opened it from there. "
                            "If macOS says that it stopped the app from changing apps, allow it in System Settings > Privacy & Security > App Management. "
                            f"Or get the new version from GitHub. ({exc.strerror or exc})") from None


def finish():
    if last:
        env = {k: v for k, v in os.environ.items() if not k.startswith("_PYI")}  # else the new version takes itself for a part of this one
        subprocess.Popen(last, env=env, cwd=Path.home(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


class Update:
    """One update at a time, in the background, for the page to follow."""

    def __init__(self):
        self.info, self.cancel, self.thread = None, threading.Event(), None
        self.state = {"state": "idle", "message": "", "fraction": 0}

    def check(self):
        info = look()
        if not (self.thread and self.thread.is_alive()):
            self.info = info
        return {**{k: v for k, v in info.items() if k != "file"}, "install": bool(info["file"])}

    def start(self, folder, end):
        """end() closes the app when the new version is ready."""
        if self.thread and self.thread.is_alive():
            return
        if not (self.info and self.info["newer"] and self.info["file"]):
            raise GenerateError("This update cannot be installed from the app. Get it from GitHub.")
        self.cancel.clear()

        def say(message, fraction):
            self.state = {"state": "running", "message": message, "fraction": fraction}

        def work():
            try:
                install(self.info, folder, say, self.cancel)
                self.state = {"state": "done", "message": "", "fraction": 1}
                end()
            except Cancelled:
                self.state = {"state": "cancelled", "message": "The update was cancelled.", "fraction": 0}
            except GenerateError as exc:
                self.state = {"state": "failed", "message": str(exc), "fraction": 0}
            except Exception as exc:  # the page must always learn that the update ended
                self.state = {"state": "failed", "message": f"The update failed. This version still works. ({type(exc).__name__}: {exc})", "fraction": 0}
        say("Starting", 0)
        self.thread = threading.Thread(target=work, daemon=True)
        self.thread.start()
