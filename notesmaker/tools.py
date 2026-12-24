"""What differs between macOS and Windows, and where external programs are. Apps opened from Finder get a tiny PATH, so check known places too."""
import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

WINDOWS = os.name == "nt"
VERSION = plistlib.loads((Path(__file__).parent.parent / "mac/Info.plist").read_bytes())["CFBundleShortVersionString"]  # the one place that holds it
QUIET = {"creationflags": subprocess.CREATE_NO_WINDOW} if WINDOWS else {}  # else each command flashes a black window
_INSIDE = [os.path.join(sys._MEIPASS, "bin")] if getattr(sys, "frozen", False) else []  # Pandoc inside the installed app
if WINDOWS:
    os.environ["NoDefaultCurrentDirectoryInExePath"] = "1"  # never run a program because it lies in the current folder
    DATA = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local", "NRVL_NotesMaker")
    _PLACES = [r"~\.local\bin", r"%APPDATA%\npm", r"%LOCALAPPDATA%\Microsoft\WinGet\Links", r"%LOCALAPPDATA%\Programs\MiKTeX\miktex\bin\x64",
               r"%ProgramFiles%\MiKTeX\miktex\bin\x64", r"%ProgramFiles%\LibreOffice\program", r"%ProgramFiles%\nodejs", r"~\.lmstudio\bin",
               r"%ProgramFiles(x86)%\Microsoft\Edge\Application", r"%ProgramFiles%\Microsoft\Edge\Application"]
else:
    DATA = Path.home() / "Library/Application Support/NRVL_NotesMaker"
    _PLACES = ["~/.local/bin", "/opt/homebrew/bin", "/usr/local/bin", "/Library/TeX/texbin", "~/.npm-global/bin", "~/.lmstudio/bin",
               "/Applications/LibreOffice.app/Contents/MacOS", "/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin"]
_EXTRA = [os.path.expanduser(os.path.expandvars(p)) for p in _PLACES]


def documents():
    """The user's Documents folder. On Windows it can be moved, for example into OneDrive."""
    if WINDOWS:
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
                return Path(os.path.expandvars(winreg.QueryValueEx(key, "Personal")[0]))
        except OSError:
            pass
    return Path.home() / "Documents"


def find(name):
    return shutil.which(name, path=os.pathsep.join([*_INSIDE, os.environ.get("PATH", os.defpath), *_EXTRA]))


def child_env():
    """PATH that includes the known places. Drops the marker that blocks claude inside claude, and gateway or model overrides."""
    env = {k: v for k, v in os.environ.items() if k not in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN")
           and not (k.startswith("ANTHROPIC_") and k.endswith("MODEL"))}
    env["PATH"] = os.pathsep.join([env.get("PATH", "")] + _EXTRA)
    return env
