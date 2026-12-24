"""Read the text in pictures with the text recognition that is part of macOS and Windows. Nothing leaves this computer."""
import json
import subprocess
import sys

from . import tools

SURE = 0.4  # macOS gives 0.3 to a line it guessed, 0.5 or 1.0 to the others
MAC = r"""
ObjC.import('Vision');
function run(paths) {
  return JSON.stringify(paths.map(path => {
    const ask = $.VNRecognizeTextRequest.alloc.init;
    ask.recognitionLevel = 0; ask.usesLanguageCorrection = true; ask.automaticallyDetectsLanguage = true;
    const work = $.VNImageRequestHandler.alloc.initWithURLOptions($.NSURL.fileURLWithPath(path), $.NSDictionary.dictionary);
    if (!work.performRequestsError($.NSArray.arrayWithObject(ask), null)) return null;
    const found = ask.results, lines = [];
    for (let i = 0; i < found.count; i++) { const best = found.objectAtIndex(i).topCandidates(1).objectAtIndex(0); lines.push([ObjC.unwrap(best.string), best.confidence]); }
    return lines;
  }));
}
"""
# Written without double quotes, because it is passed on a command line.
WINDOWS = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime]
$task = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
function Wait-For($what, $type) { $t = $task.MakeGenericMethod($type).Invoke($null, @($what)); $t.Wait(); $t.Result }
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if (-not $engine) { exit 3 }
$pages = foreach ($path in ($env:NOTESMAKER_PICTURES -split '\|')) {
  $file = Wait-For ([Windows.Storage.StorageFile]::GetFileFromPathAsync($path)) ([Windows.Storage.StorageFile])
  $stream = Wait-For ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
  $decoder = Wait-For ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
  $bitmap = Wait-For ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
  $result = Wait-For ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
  $stream.Dispose()
  [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes((@($result.Lines | ForEach-Object { $_.Text }) -join [char]10)))  + ';'
}
[Console]::Out.Write(-join $pages)
"""
BATCH = 20  # pictures per command


class OcrError(Exception):
    """Message is shown to the user as is."""


def read(paths):
    """Text of each picture, in order. Lines that the computer only guessed are marked [unclear]."""
    out = []
    for n in range(0, len(paths), BATCH):
        out += (_windows if tools.WINDOWS else _mac)([str(p) for p in paths[n:n + BATCH]])
    return out


def _run(command, **env):
    try:
        return subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=300, env={**tools.child_env(), **env}, **tools.QUIET)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise OcrError(f"Text recognition did not work ({type(exc).__name__}).") from None


def _mac(paths):
    if sys.platform != "darwin":
        raise OcrError("Text recognition works only on macOS and Windows.")
    res = _run(["/usr/bin/osascript", "-l", "JavaScript", "-e", MAC, *paths])
    if res.returncode:
        raise OcrError("macOS could not read the text in the pictures. " + res.stderr.decode("utf-8", "replace").strip()[-200:])
    pages = json.loads(res.stdout.decode("utf-8"))
    return ["\n".join(text if sure >= SURE else f"[unclear: {text}]" for text, sure in page or []) for page in pages]


def _windows(paths):
    import base64
    res = _run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", WINDOWS], NOTESMAKER_PICTURES="|".join(paths))
    if res.returncode == 3:
        raise OcrError("Windows has no text recognition for your language. Add it under Settings > Time & language > Language & region, in the options of the language.")
    if res.returncode:
        raise OcrError("Windows could not read the text in the pictures. " + res.stderr.decode("utf-8", "replace").strip()[:200])
    return [base64.b64decode(page).decode("utf-8") for page in res.stdout.decode("ascii").strip().split(";")[:-1]]
