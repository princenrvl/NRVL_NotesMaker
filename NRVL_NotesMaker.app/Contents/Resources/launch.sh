#!/bin/bash
# Starts run.sh, which must stay in the same folder as this app.
folder="$(cd "$(dirname "$0")/../../.." && pwd)"
say() { /usr/bin/osascript -e 'on run a' -e 'display alert "NRVL_NotesMaker" message (item 1 of a)' -e 'end run' "$1" >/dev/null; }
if ! head -c 1 "$folder/run.sh" >/dev/null 2>&1; then
  say "Cannot open $folder. If you moved the app, put it back in its NRVL_NotesMaker folder. If not, allow NRVL_NotesMaker in System Settings > Privacy & Security > Files and Folders, then open it again."
  exit 1
fi
mkdir -p "$folder/.work"
log="$folder/.work/log.txt"
"$folder/run.sh" >"$log" 2>&1
code=$?
if [ $code -ne 0 ] && [ $code -ne 143 ]; then say "The app could not start. $(tail -n 3 "$log")"; fi
