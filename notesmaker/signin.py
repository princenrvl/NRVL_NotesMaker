"""Sign in to claude or codex through the command's own login. It opens the provider's page in the browser, so this app never sees a password or key."""
import re
import subprocess
import threading

from . import tools
from .generate import GenerateError, _kill

COMMANDS = {"claude": (["auth", "status"], ["auth", "login"]), "codex": (["login", "status"], ["login"])}
WAIT = 5 * 60  # seconds to finish on the provider's page


def signed_in(provider):
    """True, False, or None when the command does not say, for example an older version."""
    exe = tools.find(provider)
    if not exe:
        return None
    try:
        p = subprocess.run([exe, *COMMANDS[provider][0]], stdin=subprocess.DEVNULL, capture_output=True, timeout=15, env=tools.child_env(), **tools.QUIET)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if re.search(rb'"loggedIn":\s*false|not logged in', p.stdout + p.stderr, re.I):
        return False
    return True if p.returncode == 0 else None


class SignIn:
    """One sign-in at a time. Starting again opens a new page and ends the one before."""
    def __init__(self):
        self.provider, self.proc, self.error, self.lock = None, None, "", threading.Lock()

    def state(self, provider):
        if provider == self.provider and self.proc:
            return {"signed": False, "waiting": True, "error": ""}
        return {"signed": signed_in(provider), "waiting": False, "error": self.error if provider == self.provider else ""}

    def start(self, provider):
        exe = tools.find(provider)
        if not exe:
            raise GenerateError(f"The {provider} command was not found on this computer. Install it, then open NRVL_NotesMaker again.")
        with self.lock:
            self.stop()
            try:
                proc = subprocess.Popen([exe, *COMMANDS[provider][1]], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                        env=tools.child_env(), start_new_session=True, **tools.QUIET)
            except OSError as exc:
                raise GenerateError(f"The sign-in could not start ({exc}).") from None
            self.provider, self.proc, self.error = provider, proc, ""
        threading.Thread(target=self._follow, args=(provider, proc), daemon=True).start()

    def _follow(self, provider, proc):
        try:
            out, error = proc.communicate(timeout=WAIT)[0].decode("utf-8", "replace"), ""
            if proc.returncode or signed_in(provider) is False:
                # The sign-in address holds one-time codes, so it is never shown.
                said = re.sub(r"\x1b\[[0-9;]*m|https?://\S+|Paste code here if prompted >", "", out).split("\n")
                last = next((s.strip() for s in reversed(said) if s.strip()), "")
                error = "The sign-in did not finish. Try again." + (f" It said: {last[:200]}" if last else "")
        except subprocess.TimeoutExpired:
            _kill(proc)
            error = f"The sign-in was not finished within {WAIT // 60} minutes. Try again."
        with self.lock:
            if self.proc is proc:  # not replaced by a newer sign-in
                self.proc, self.error = None, error

    def stop(self):
        proc, self.proc = self.proc, None
        if proc and proc.poll() is None:
            _kill(proc)
