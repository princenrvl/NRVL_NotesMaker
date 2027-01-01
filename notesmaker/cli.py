"""Command line entry used by the skill. Runs the same conversion as the GUI."""
import argparse
import os
import signal
import sys
import tempfile
from pathlib import Path

from . import brand
from .extract import ExtractError
from .generate import GenerateError
from .usage import Usage
from .pipeline import OUTPUTS, PROVIDERS, choose, convert, coverage_text, extract_all


def main(argv=None):
    ap = argparse.ArgumentParser(prog="run.sh", description="Turn teaching files into LaTeX notes, HTML notes, or both.")
    ap.add_argument("files", nargs="+", help="one or more files; they become one set of notes")
    ap.add_argument("--output", choices=OUTPUTS, default="both")
    ap.add_argument("--provider", choices=[p for p in PROVIDERS if p != "paste"], default="claude", help="AI to use; file content is sent to it")
    ap.add_argument("--service", default="", help="for --provider api: gemini, groq, openrouter, or an https address. The key is read from NOTESMAKER_API_KEY")
    ap.add_argument("--model", default="", help="the model name, for example opus with claude (default: sonnet for claude, the default of codex or copilot)")
    ap.add_argument("--solve", action="store_true", help="the files are question papers: solve each question step by step")
    ap.add_argument("--images", action="store_true", help="add public domain and CC0 images; search words are sent to Wikimedia Commons or Openverse")
    ap.add_argument("--out", default=".", help="folder to create the notes folder in (default: current folder)")
    args = ap.parse_args(argv)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))  # so a stopped run also stops its AI command
    with tempfile.TemporaryDirectory(prefix="notesmaker-") as tmp:
        sources, errors = extract_all([(f, Path(f).name) for f in args.files], Path(tmp, "images"))
        for e in errors:
            print(f"SKIPPED {e['name']}: {e['message']}", file=sys.stderr)
        if not sources:
            print("No readable files, so no notes were made.", file=sys.stderr)
            return 1
        where = {"local": "the model on this computer", "api": args.service}.get(args.provider, args.provider)
        print(f"File content is sent to {where}. Speaker notes are not sent.", flush=True)
        last, used = [None], Usage()

        def progress(message, fraction):
            part = message.split(":")[0]
            if part != last[0]:
                last[0] = part
                print(part, flush=True)
        try:
            result = convert(sources, args.output, args.provider, args.out, progress, brand=brand.load(), logo=brand.logo(), images=args.images, solve=args.solve,
                             **choose(args.provider, args.service, args.model, os.environ.get("NOTESMAKER_API_KEY", ""), used.add))
        except (GenerateError, ExtractError) as exc:
            print(f"FAILED: {exc}", file=sys.stderr)
            if used.calls:
                print(f"AI used: {used.line()}")
            return 1
    print(f"Saved in: {Path(result['folder']).resolve()}")
    for name in result["files"].values():
        print(f"  {name}")
    print(f"AI used: {used.line()}")
    print("AI can make mistakes. Check every answer, number and fact before you use or share these notes.")
    for w in result["warnings"]:
        print(f"WARNING: {w}")
    print(coverage_text(result["coverage"]), end="")
    if args.output != "html" and not result["compiler"]:
        print("LaTeX not checked: no pdflatex on this computer. Upload the Overleaf zip instead.")
    return 2 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
