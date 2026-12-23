#!/bin/bash
# No arguments: open the app. With files: convert them (same code as the app).
set -u
app="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin:/Library/Frameworks/Python.framework/Versions/Current/bin:$HOME/.local/bin"
py="$app/.venv/bin/python"
if ! "$py" -c "import flask, pptx, pdfplumber" 2>/dev/null; then
  base="$(command -v python3.13 || command -v python3.12 || command -v python3.11 || command -v python3 || true)"
  if [ -z "$base" ] || ! "$base" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
    echo "NRVL_NotesMaker needs Python 3.10 or newer. Get it from https://www.python.org/downloads/" >&2; exit 1
  fi
  echo "First start: setting up inside $app/.venv" >&2
  { "$base" -m venv --clear "$app/.venv" && "$py" -m pip install -q -r "$app/requirements.txt"; } >&2 \
    || { echo "Setup failed. Check the internet connection and try again." >&2; exit 1; }
fi
export PYTHONPATH="$app"
if [ $# -eq 0 ]; then exec "$py" -m notesmaker.server; else exec "$py" -m notesmaker.cli "$@"; fi
