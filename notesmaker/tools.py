"""Find external programs. Apps opened from Finder get a tiny PATH, so check known places too."""
import os
import shutil

_EXTRA = [
    os.path.expanduser("~/.local/bin"), "/opt/homebrew/bin", "/usr/local/bin", "/Library/TeX/texbin",
    os.path.expanduser("~/.npm-global/bin"), "/Applications/LibreOffice.app/Contents/MacOS",
    "/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin",
]


def find(name):
    return shutil.which(name) or shutil.which(name, path=os.pathsep.join(_EXTRA))


def child_env():
    """PATH that includes the known places; drops the marker that blocks claude inside claude."""
    env = {k: v for k, v in os.environ.items() if k not in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT")}
    env["PATH"] = os.pathsep.join([env.get("PATH", "")] + _EXTRA)
    return env
