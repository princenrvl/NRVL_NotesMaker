"""Find external programs. Apps opened from Finder get a tiny PATH, so check known places too."""
import os
import shutil
import sys

_INSIDE = [os.path.join(sys._MEIPASS, "bin")] if getattr(sys, "frozen", False) else []  # Pandoc inside the Mac app
_EXTRA = [
    os.path.expanduser("~/.local/bin"), "/opt/homebrew/bin", "/usr/local/bin", "/Library/TeX/texbin",
    os.path.expanduser("~/.npm-global/bin"), os.path.expanduser("~/.lmstudio/bin"), "/Applications/LibreOffice.app/Contents/MacOS",
    "/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin",
]


def find(name):
    return shutil.which(name, path=os.pathsep.join([*_INSIDE, os.environ.get("PATH", os.defpath), *_EXTRA]))


def child_env():
    """PATH that includes the known places. Drops the marker that blocks claude inside claude, and gateway or model overrides."""
    env = {k: v for k, v in os.environ.items() if k not in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN")
           and not (k.startswith("ANTHROPIC_") and k.endswith("MODEL"))}
    env["PATH"] = os.pathsep.join([env.get("PATH", "")] + _EXTRA)
    return env
