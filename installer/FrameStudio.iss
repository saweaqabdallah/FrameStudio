; Frame Studio Native — Inno Setup 6 alternative installer (Win7 SP1+ x64, per-user)
; Build on Windows: iscc /DPayloadDir=<built app folder> installer\FrameStudio.iss
#define MyAppName "Frame Studio Native"
#define MyAppVersion "1.4.7"
#define MyAppExeName "FrameStudio.exe"
#ifndef PayloadDir
  #define PayloadDir "..\dist\FrameStudio"
#endif
[Setup]
AppId={{8F3A2C41-7B6D-4E2A-9C1F-FRAMESTUDIO1}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher=Frame Studio contributors
DefaultDirName={localappdata}\FrameStudio
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
MinVersion=6.1sp1
LicenseFile=..\LICENSE
OutputBaseFilename=FrameStudio-Setup-x64
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"
[Files]
Source: "{#PayloadDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; Never overwrite user data on upgrade:
Source: "{#PayloadDir}\Data\*"; DestDir: "{app}\Data"; Flags: onlyifdoesntexist recursesubdirs skipifsourcedoesntexist
[Icons]
Name: "{autoprograms}\Frame Studio"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\Frame Studio"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon
[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch Frame Studio"; Flags: nowait postinstall skipifsilent
[UninstallDelete]
; Program files only — Data\ (projects/settings) is intentionally preserved.
Type: filesandordirs; Name: "{app}\App"
