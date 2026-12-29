; Inno Setup: installs Marks for the current user only
[Setup]
AppId={{6E0B5C1D-7A43-4C1B-9C38-2D1F6B7E5A90}
AppName=Marks
AppVersion={#Version}
AppPublisher=Marks
DefaultDirName={localappdata}\Programs\Marks
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=Marks-Setup-{#Version}
SetupIconFile=..\marks\marks.ico
UninstallDisplayIcon={app}\Marks.exe
WizardStyle=modern
Compression=lzma2/fast
SolidCompression=no
AppMutex=Local\MarksApp
CloseApplications=yes

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\Marks\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Marks"; Filename: "{app}\Marks.exe"; AppUserModelID: "Marks.App"
Name: "{autodesktop}\Marks"; Filename: "{app}\Marks.exe"; AppUserModelID: "Marks.App"

[Run]
Filename: "{app}\Marks.exe"; Description: "Open Marks"; Flags: nowait postinstall skipifsilent
