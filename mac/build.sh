#!/bin/bash
# Builds dist/NRVL_NotesMaker.dmg for Apple Silicon. Usage: mac/build.sh. DMG=other.dmg writes another file.
# PANDOC=/path/to/pandoc chooses the Pandoc to put inside. Its macOS requirement becomes the app's requirement.
set -euo pipefail
cd "$(dirname "$0")/.."
PANDOC="${PANDOC:-$(command -v pandoc)}"
[ "$(lipo -archs "$PANDOC")" = arm64 ] || { echo "This Pandoc is not an arm64 program: $PANDOC" >&2; exit 1; }
[ -x .venv/bin/python ] || { echo "Run ./run.sh once first. It creates .venv." >&2; exit 1; }
.venv/bin/python -c "import PyInstaller" 2>/dev/null || .venv/bin/pip install -q pyinstaller
build=.work/build
app="$build/dmg/NRVL_NotesMaker.app"
rm -rf "$build" && mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources" dist

.venv/bin/pyinstaller --noconfirm --log-level ERROR --name server --distpath "$build/py" --workpath "$build/tmp" --specpath "$build" \
  --paths "$PWD" --add-data "$PWD/notesmaker/web:notesmaker/web" --add-data "$PWD/assets/icon.svg:assets" --add-data "$PWD/mac/Info.plist:mac" \
  --add-binary "$(readlink -f "$PANDOC"):bin" --collect-data pptx --target-arch arm64 mac/server_entry.py

need=$(find "$build/py" -type f \( -name '*.so' -o -name '*.dylib' -o -perm +111 \) -exec vtool -show-build {} \; 2>/dev/null | awk '/minos/{print $2}; END{print "13.0"}' | sort -V | tail -1)
cp mac/Info.plist "$app/Contents/Info.plist"
plutil -replace LSMinimumSystemVersion -string "$need" "$app/Contents/Info.plist"
clang -Os -fobjc-arc -Wall -Werror -Wno-arc-retain-cycles -arch arm64 -mmacosx-version-min=13.0 -framework Cocoa -framework WebKit mac/main.m -o "$app/Contents/MacOS/NRVL_NotesMaker"
cp -R "$build/py/server" "$app/Contents/Resources/server"
cp assets/icon.icns mac/NOTICES.txt LICENSE "$app/Contents/Resources/"
# No Apple Developer ID yet, so this only proves that the files are intact.
codesign --force --sign - "$app"
codesign --verify --deep --strict "$app"

ln -s /Applications "$build/dmg/Applications"
hdiutil create -quiet -ov -volname NRVL_NotesMaker -srcfolder "$build/dmg" -format UDZO "${DMG:=dist/NRVL_NotesMaker.dmg}"
echo "$DMG: $(du -h "$DMG" | cut -f1 | tr -d ' '), needs macOS $need or newer"
