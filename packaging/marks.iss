; Inno Setup: installs Marks for the current user only
[Setup]
AppId={{6E0B5C1D-7A43-4C1B-9C38-2D1F6B7E5A90}
AppName=Marks
AppVersion={#Version}
AppPublisher=Marks
DefaultDirName={localappdata}\Programs\Marks
DisableProgramGroupPage=yes
DisableDirPage=no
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

[Code]
const
  UninstallKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{#emit SetupSetting("AppId")}_is1';

function Previous(): String;
begin
  if not RegQueryStringValue(HKCU, ExpandConstant(UninstallKey), 'Inno Setup: App Path', Result) then
    Result := '';
end;

function HasOtherFiles(Folder: String): Boolean;
var
  Found: TFindRec;
begin
  Result := False;
  if FileExists(Folder + '\Marks.exe') or DirExists(Folder + '\_internal') then
    Exit;
  if FindFirst(Folder + '\*', Found) then
  try
    repeat
      Result := (Found.Name <> '.') and (Found.Name <> '..');
    until Result or not FindNext(Found);
  finally
    FindClose(Found);
  end;
end;

{ Marks is installed without administrator rights, so not every folder is possible. }
function CanWrite(Folder: String): Boolean;
var
  Parent, Test: String;
begin
  while not DirExists(Folder) do begin
    Parent := ExtractFileDir(Folder);
    if (Parent = '') or (Parent = Folder) then begin
      Result := False;
      Exit;
    end;
    Folder := Parent;
  end;
  Test := AddBackslash(Folder) + 'marks-setup-test';
  Result := CreateDir(Test);
  if Result then
    RemoveDir(Test);
end;

{ The Library is an ordinary folder, often also named Marks: the program must not land between documents. }
function NextButtonClick(CurPageID: Integer): Boolean;
var
  Folder, Problem: String;
begin
  Result := True;
  if CurPageID <> wpSelectDir then
    Exit;
  Folder := RemoveBackslashUnlessRoot(WizardDirValue);
  if CompareText(Folder, ExpandConstant('{%USERPROFILE}\Marks')) = 0 then
    Problem := 'Marks keeps your documents in this folder. Choose another folder for the program.'
  else if HasOtherFiles(Folder) then
    Problem := 'This folder already holds other files. Choose an empty or a new folder.'
  else if not CanWrite(Folder) then
    Problem := 'Marks cannot be installed here, because your account may not write to this folder. Choose another folder, for example D:\Marks.';
  if Problem <> '' then begin
    SuppressibleMsgBox(Problem, mbError, MB_OK, IDOK);
    Result := False;
  end;
end;

{ In a new place, the program in the old place is removed first. Documents and settings are elsewhere and stay. }
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Old: String;
  Code: Integer;
begin
  Result := '';
  Old := RemoveBackslashUnlessRoot(Previous());
  if (Old = '') or (CompareText(Old, RemoveBackslashUnlessRoot(WizardDirValue)) = 0) or not FileExists(Old + '\unins000.exe') then
    Exit;
  if not Exec(Old + '\unins000.exe', '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART', '', SW_HIDE, ewWaitUntilTerminated, Code) or (Code <> 0) then
    Result := 'Marks could not be removed from ' + Old + '. Remove it in Windows Settings, under Apps, then run this installer again.';
end;
