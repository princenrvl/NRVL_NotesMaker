; Makes dist\NRVL_NotesMaker-Setup.exe with Inno Setup. win\build.ps1 passes the version.
[Setup]
AppId={{6B0E6C0B-5B0C-4B0B-9B63-7E1D2D0A24F5}
AppName=NRVL_NotesMaker
AppVersion={#Version}
AppPublisher=NRVL Apps
AppPublisherURL=https://github.com/princenrvl/NRVL_NotesMaker
; For this user only, so no administrator password is needed.
PrivilegesRequired=lowest
DefaultDirName={autopf}\NRVL_NotesMaker
DisableProgramGroupPage=yes
DisableDirPage=yes
LicenseFile=..\LICENSE
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\NRVL_NotesMaker.exe
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir=..\dist
OutputBaseFilename=NRVL_NotesMaker-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=force

[InstallDelete]
; Parts of an older version must not stay beside the new ones.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\.work\build\py\NRVL_NotesMaker\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"
Source: "..\mac\NOTICES.txt"; DestDir: "{app}"

[Tasks]
Name: desktopicon; Description: "Put an icon on the desktop"

[Icons]
Name: "{autoprograms}\NRVL_NotesMaker"; Filename: "{app}\NRVL_NotesMaker.exe"
Name: "{autodesktop}\NRVL_NotesMaker"; Filename: "{app}\NRVL_NotesMaker.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\NRVL_NotesMaker.exe"; Description: "Open NRVL_NotesMaker"; Flags: nowait postinstall skipifsilent
Filename: "{app}\NRVL_NotesMaker.exe"; Flags: nowait; Check: Updating

[Code]
// The app starts this installer with /UPDATE=1 and closes; the new version then opens by itself.
function Updating: Boolean;
begin
  Result := ExpandConstant('{param:UPDATE|0}') = '1';
end;
