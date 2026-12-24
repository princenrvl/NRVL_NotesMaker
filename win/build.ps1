# Builds dist\NRVL_NotesMaker-Setup.exe on 64-bit Windows. Usage: win\build.ps1 -Pandoc path\to\pandoc.exe
# Needs Inno Setup 6, and Python with requirements.txt and pyinstaller installed.
param([Parameter(Mandatory)] [string] $Pandoc)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot)
$root = (Get-Location).Path
$version = [regex]::Match((Get-Content mac/Info.plist -Raw), "ShortVersionString</key><string>([\d.]+)").Groups[1].Value
if (Test-Path .work/build) { Remove-Item .work/build -Recurse -Force }
python -m PyInstaller --noconfirm --log-level ERROR --windowed --name NRVL_NotesMaker --icon "$root/assets/icon.ico" `
  --distpath .work/build/py --workpath .work/build/tmp --specpath .work/build --paths $root `
  --add-data "$root/notesmaker/web;notesmaker/web" --add-data "$root/assets/icon.svg;assets" --add-data "$root/mac/Info.plist;mac" `
  --add-binary "$((Resolve-Path $Pandoc).Path);bin" --collect-data pptx mac/server_entry.py
if ($LASTEXITCODE) { throw "PyInstaller failed" }
$iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe", "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6 was not found. Get it from https://jrsoftware.org/isdl.php" }
& $iscc /Qp "/DVersion=$version" win/installer.iss
if ($LASTEXITCODE) { throw "Inno Setup failed" }
Get-Item dist/NRVL_NotesMaker-Setup.exe | Select-Object Name, Length
