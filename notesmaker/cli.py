"""Command line entry used by the skill. Runs the same conversion as the GUI."""
import argparse
import signal
import sys
import tempfile
from pathlib import Path

from .extract import ExtractError
from .generate import GenerateError
from .pipeline import OUTPUTS, convert, coverage_text, extract_all


def main(argv=None):
    ap = argparse.ArgumentParser(prog="run.sh", description="Turn teaching files into LaTeX notes, HTML notes, or both.")
    ap.add_argument("files", nargs="+", help="one or more files; they become one set of notes")
    ap.add_argument("--output", choices=OUTPUTS, default="both")
    ap.add_argument("--provider", choices=("claude", "codex"), default="claude", help="AI command to use; file content is sent to it")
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
        print(f"File content is sent to {args.provider}. Speaker notes are not sent.", flush=True)
        last = [None]

        def progress(message, fraction):
            part = message.split(":")[0]
            if part != last[0]:
                last[0] = part
                print(part, flush=True)
        try:
            result = convert(sources, args.output, args.provider, args.out, progress)
        except (GenerateError, ExtractError) as exc:
            print(f"FAILED: {exc}", file=sys.stderr)
            return 1
    print(f"Saved in: {Path(result['folder']).resolve()}")
    for name in result["files"].values():
        print(f"  {name}")
    for w in result["warnings"]:
        print(f"WARNING: {w}")
    print(coverage_text(result["coverage"]), end="")
    if args.output != "html" and not result["compiler"]:
        print("LaTeX not checked: no pdflatex on this Mac. Upload the Overleaf zip instead.")
    return 2 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
