"""Notes with a chat app that no program can call, such as Copilot in Windows. The user carries the messages and the answer."""
import json
import re
import subprocess
import threading
import time
import webbrowser

from . import tools
from .generate import SCHEMA, Cancelled, GenerateError, mend, read_json

NAME = "Copilot (copy and paste)"
SITE = "https://copilot.microsoft.com/"
# shortcut: Microsoft gives different limits for one message, from 4,000 to 16,000 characters. Raise or lower this when Copilot changes.
MESSAGE = 7500  # characters
ROOM = 3500     # characters of source per round: the answer is several times longer, and Copilot stops long answers early
CONTINUE = "Your answer stopped early. Continue exactly where it stopped, with the very next character. Repeat nothing. Use one code block again."


def shape(schema):
    """The schema in a short notation. The full JSON Schema would fill a message of its own."""
    if "anyOf" in schema:
        return "\n | ".join(shape(s) for s in schema["anyOf"])
    if "enum" in schema:
        return "|".join(json.dumps(v) for v in schema["enum"])
    if schema["type"] == "array":
        return f"[{shape(schema['items'])}, ...]"
    if schema["type"] == "object":
        return "{" + ", ".join(f'"{k}": {shape(v)}' for k, v in schema["properties"].items()) + "}"
    return schema["type"]


def messages(text):
    """Cut a long prompt into messages that fit, at line ends where possible."""
    parts = []
    while len(text) > MESSAGE:
        cut = text.rfind("\n", MESSAGE // 2, MESSAGE)
        cut = MESSAGE if cut < 0 else cut + 1
        parts.append(text[:cut])
        text = text[cut:]
    parts.append(text)
    total = len(parts)
    if total == 1:
        return parts
    return [f"Message {n} of {total}. " + ("Do not start yet. Reply only: OK\n\n" if n < total else "This is the last one. Now do the whole task.\n\n") + p for n, p in enumerate(parts, 1)]


def state(text):
    """"done", "more" when the JSON stops early, or "bad". A second value shows the place of a slip in the JSON."""
    if "{" not in text:
        return "bad", ""
    text = text[text.index("{"):]
    try:
        read_json(text)
        return "done", ""
    except GenerateError:
        pass
    text = mend(text)
    try:
        json.JSONDecoder(strict=False).raw_decode(text)
    except json.JSONDecodeError as exc:
        # An unclosed string is reported where it starts, any other early stop at the end of the text.
        if exc.msg.startswith("Unterminated") or exc.pos >= len(text.rstrip()) - 5:
            return "more", ""
        return "bad", " ".join(text[max(0, exc.pos - 40):exc.pos + 40].split())
    return "bad", ""


class Desk:
    """Holds the message that waits for the user, and the answer pieces that came back."""

    def __init__(self, note=None):
        self.note, self.lock = note, threading.Lock()
        self.number, self.ask, self.pieces, self.answer, self.last, self.used = 0, None, [], None, None, None

    def show(self):
        """What the page needs, or None when nothing waits for the user."""
        with self.lock:
            return self.ask and {**self.ask, "pieces": len(self.pieces)}

    def give(self, number, text):
        """Take one pasted piece. Returns "done" or "more". Raises GenerateError, and keeps the earlier pieces, when it cannot be used."""
        piece = re.sub(r"^\s*```\w*[ \t]*\n|\n?[ \t]*```\s*$", "", text.replace("\r\n", "\n"))
        with self.lock:
            if not self.ask or self.ask["id"] != number:
                raise GenerateError("This answer belongs to an earlier message.")
            if not self.pieces and piece.strip() == self.used:
                raise GenerateError("You already used this answer. "
                                    + ("Send the correction message to Copilot, then paste its new answer." if self.ask["again"] else "Copy the messages of this round into Copilot, then paste its new answer."))
            kind, place = state("".join([*self.pieces, piece]))
            if kind == "bad" or (kind == "more" and '"' not in piece):  # any chat text fits inside an unfinished string
                if place and not self.pieces and piece.lstrip().startswith("{"):
                    raise GenerateError(f"Copilot made a typing mistake in its answer, often a missing quotation mark or comma, near this text: {place} "
                                        "Correct it in the box and select Use this answer again, or ask Copilot to write the answer again.")
                raise GenerateError("This text cannot be used. In Copilot, use the copy button of the code block that starts with { and paste that. If it still fails, select Start this answer again and ask Copilot to write the answer again."
                                    if self.pieces else "This is not the answer the app needs. In Copilot, use the copy button of the code block that starts with { and paste that.")
            self.pieces.append(piece)
            if kind == "done":
                self.answer = "".join(self.pieces)
                self.used = self.answer.strip()
            return kind

    def restart(self):
        with self.lock:
            self.pieces = []

    def skip(self):
        """Keep the answer before a correction. generate() then uses the better one it already has."""
        with self.lock:
            if self.ask and self.ask["again"]:
                self.answer = ""

    def call(self, provider, prompt, cancel, tick, schema=SCHEMA):
        """Used by generate() in place of a command."""
        # A second try has the first prompt plus the faults. Copilot still has the first one in the same chat.
        again = self.last is not None and prompt.startswith(self.last)
        if again:
            text = (prompt[len(self.last):].strip() or "Your last answer did not have the right form. Write all of it again.") + "\nUse the same JSON form, in one code block."
        else:
            text = f"{prompt}\nReply with one JSON object only, inside one ```json code block. Write each backslash inside a string as two. " \
                   f"Fill every field. The form, where a|b means one of these:\n{shape(schema)}\n"
        part = re.search(r"^This is part (\d+) of (\d+) of one document", prompt, re.M)  # the first match is the app's own line, before the source
        saved, self.last = self.last is not None and not again, prompt
        with self.lock:
            self.number += 1
            self.pieces, self.answer = [], None
            self.ask = {"id": self.number, "again": again, "saved": saved, "round": part and [int(part[1]), int(part[2])], "messages": messages(text), "more": CONTINUE}
        start = time.monotonic()
        try:
            while self.answer is None:
                if cancel and cancel.is_set():
                    raise Cancelled()
                tick(int(time.monotonic() - start))
                time.sleep(0.2)
        finally:
            with self.lock:
                self.ask = None
        if not self.answer:
            raise GenerateError("The correction was skipped.")
        if self.note:  # Copilot shows no token counts; about four characters make one token
            self.note(model="Microsoft Copilot", input=len(text) // 4, output=len(self.answer) // 4, estimated=True)
        return read_json(self.answer)
    call.room = ROOM


def open_copilot():
    """Open the Copilot app of Windows, or its website in the user's own browser, where they are signed in."""
    if tools.WINDOWS:
        import os
        import winreg
        try:
            winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "ms-copilot"))
            os.startfile("ms-copilot:")
            return
        except OSError:
            pass  # the app is not installed
        webbrowser.open(SITE)
    else:
        subprocess.run(["/usr/bin/open", SITE], check=False)
