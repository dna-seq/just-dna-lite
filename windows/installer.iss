; Build locally (CI does the same in .github/workflows/release.yml; use its UV_VERSION):
;   pwsh windows/fetch-uv.ps1 -UvVersion 0.7.8
;   windows\uv.exe run --with Pillow python windows/generate_icon.py
;   "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" /DAPP_VERSION=<version> windows\installer.iss
; uv.exe and icon.ico are build inputs and are gitignored; never commit them.

#define MyAppName "Just DNA Lite"
#ifndef APP_VERSION
  #define APP_VERSION "0.2.1"
#endif
#define MyAppVersion APP_VERSION
#define MyAppPublisher "dna-seq"
#define MyAppURL "https://github.com/dna-seq/just-dna-lite"
#define MyAppExeName "just-dna-lite.bat"

[Setup]
AppId={{B9F4C2A1-7D3E-4A5B-8C1F-2E6D9A3B7C4D}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/issues
AppUpdatesURL={#MyAppURL}/releases
DefaultDirName={autopf}\JustDNALite
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
LicenseFile=..\LICENSE
OutputDir=..\dist
OutputBaseFilename=JustDNALite-{#MyAppVersion}-Setup
SetupIconFile=icon.ico
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
; The default adds to the older version's uninstall record, and 0.3.29 and before recorded "delete the data folder": after an
; update their entry still ran and the genomes went without a question (issue 53). Files only an old version had stay behind.
UninstallLogMode=overwrite
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
; uv binary
Source: "uv.exe"; DestDir: "{app}"; Flags: ignoreversion

; Application source (excluding dev/runtime artifacts)
Source: "..\pyproject.toml"; DestDir: "{app}\app"; Flags: ignoreversion
; pyproject.toml names README.md as the package readme; uv sync cannot build the root package without it
Source: "..\README.md"; DestDir: "{app}\app"; Flags: ignoreversion
Source: "..\uv.lock"; DestDir: "{app}\app"; Flags: ignoreversion
Source: "..\modules.yaml"; DestDir: "{app}\app"; Flags: ignoreversion
Source: "..\.python-version"; DestDir: "{app}\app"; Flags: ignoreversion
Source: "..\.env.template"; DestDir: "{app}\app"; Flags: ignoreversion
Source: "..\dagster.yaml.template"; DestDir: "{app}\app"; Flags: ignoreversion
Source: "..\src\*"; DestDir: "{app}\app\src"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\just-dna-pipelines\*"; DestDir: "{app}\app\just-dna-pipelines"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "__pycache__,*.pyc,.ruff_cache,.venv"
; The interface, built before the installer is made (src/just_dna_lite/ui_build.py): a person's computer builds nothing
Source: "..\ui\*"; DestDir: "{app}\app\ui"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "\node_modules,\.bun,\.astro"
Source: "..\images\*"; DestDir: "{app}\app\images"; Flags: ignoreversion recursesubdirs createallsubdirs
; The FAQ page renders this file
Source: "..\docs\FAQ.md"; DestDir: "{app}\app\docs"; Flags: ignoreversion

; Launcher script
Source: "just-dna-lite.bat"; DestDir: "{app}"; Flags: ignoreversion

; Icon
Source: "icon.ico"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; IconFilename: "{app}\icon.ico"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; IconFilename: "{app}\icon.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall skipifsilent shellexec

[UninstallDelete]
; Never the data folder here: it holds the person's genomes and reports, and [Code] asks about it (issue 53)
Type: filesandordirs; Name: "{app}\app\.venv"
Type: filesandordirs; Name: "{app}\app\.web"
Type: filesandordirs; Name: "{app}\app\.states"

[Code]
{ The person's genomes, results and reports stay unless they say otherwise. A silent uninstall has no one to ask and
  keeps them; installing again into the same folder finds them. The settings file (.env) stays either way. }
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Data: String;
begin
  if (CurUninstallStep <> usPostUninstall) or UninstallSilent then
    exit;
  Data := ExpandConstant('{app}\app\data');
  if not DirExists(Data) then
    exit;
  if MsgBox('Do you also want to delete your genomes, results and reports?' + #13#10#13#10 +
            'They are in ' + Data + #13#10#13#10 +
            'No keeps them: installing {#MyAppName} again in the same folder finds them.' + #13#10 +
            'Yes deletes them for good.',
            mbConfirmation, MB_YESNO or MB_DEFBUTTON2) <> IDYES then
    exit;
  if not DelTree(Data, True, True, True) then
    MsgBox('Some files could not be deleted. What is left is in ' + Data, mbError, MB_OK);
end;
