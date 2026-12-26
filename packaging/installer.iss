; Inno Setup recipe. Installs for the current user only, so it needs no administrator.
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{6E0B7C1E-4C0B-4B8E-9C59-5E2C6A7D1F43}
AppName=Skill Receipts
AppVersion={#AppVersion}
AppPublisher=joeyhlu
AppPublisherURL=https://github.com/joeyhlu/skill-receipts
AppSupportURL=https://github.com/joeyhlu/skill-receipts/issues
DefaultDirName={autopf}\Skill Receipts
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
LicenseFile=..\LICENSE
OutputDir=..\dist
OutputBaseFilename=SkillReceipts-Setup
SetupIconFile=app.ico
UninstallDisplayIcon={app}\SkillReceipts.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: desktopicon; Description: "Put a shortcut on the desktop"; Flags: unchecked

[InstallDelete]
; Files of an older version must not mix with the new ones.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\SkillReceipts\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Skill Receipts"; Filename: "{app}\SkillReceipts.exe"
Name: "{autodesktop}\Skill Receipts"; Filename: "{app}\SkillReceipts.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\SkillReceipts.exe"; Description: "Open Skill Receipts"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{localappdata}\Skill Receipts"
