; Elmohamdy Darkroom - Inno Setup script (per-user install, no admin rights)
; Location: installer\ElmohamdyDarkroom.iss (repo root; darkroom-src is manifest-pinned and untouched)
; RepoRoot is injected by CI: ISCC.exe /DRepoRoot=<absolute repo root> /DAppVersion=<ver>
; Packages the PyInstaller onedir output at <RepoRoot>\dist\ElmohamdyDarkroom\
; (built by ci-darkroom-run.ps1 with --distpath $Root\dist).
; The installer is UNSIGNED: Windows SmartScreen will warn on first run.
; Not client-ready until a signing decision is made.

#ifndef RepoRoot
  #define RepoRoot SourcePath + "\.."
#endif
#ifndef AppVersion
  #define AppVersion "0.0.0-dev"
#endif

#define AppName "Elmohamdy Darkroom"
#define AppPublisher "Mahmoud Elmohamdy"
#define AppExeName "ElmohamdyDarkroom.exe"

[Setup]
AppId={{8F3E2A1C-7D4B-4E5F-9A6B-1C2D3E4F5A6B}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={localappdata}\Programs\ElmohamdyDarkroom
DefaultGroupName={#AppName}
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir={#RepoRoot}\installer-out
OutputBaseFilename=ElmohamdyDarkroom-Setup-{#AppVersion}
; lzma2/fast: compile time vs size tradeoff to be measured on the first run
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
DisableProgramGroupPage=yes
UninstallDisplayName={#AppName}
UninstallDisplayIcon={app}\{#AppExeName}

[Files]
Source: "{#RepoRoot}\dist\ElmohamdyDarkroom\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExeName}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExeName}"; Description: "Launch {#AppName}"; Flags: nowait postinstall skipifsilent
