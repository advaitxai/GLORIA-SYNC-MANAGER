[Setup]
AppId={{3DF65BB0-237D-44C5-A5EA-7DE315CFCC17}
AppName=Gloria Sync Manager
AppVersion=0.2.1
AppPublisher=Gloria Enterprise
DefaultDirName={localappdata}\Programs\Gloria Sync Manager
DefaultGroupName=Gloria Enterprise
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
OutputDir=dist
OutputBaseFilename=GloriaSyncManager-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\GloriaSyncManager.exe
SetupLogging=yes
CloseApplications=no
RestartApplications=no

[Files]
Source: "dist\GloriaSyncManager.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "docs\Employee-Guide.md"; DestDir: "{app}\docs"; Flags: ignoreversion

[Icons]
Name: "{group}\Gloria Sync Manager"; Filename: "{app}\GloriaSyncManager.exe"

[Run]
Filename: "{app}\GloriaSyncManager.exe"; Description: "Open Gloria Sync Manager"; Flags: nowait postinstall skipifsilent

[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /T /IM GloriaSyncManager.exe',
    '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Result := '';
end;

[UninstallRun]
Filename: "{app}\GloriaSyncManager.exe"; Parameters: "--remove-schedule"; Flags: runhidden; RunOnceId: "RemoveGloriaTask"
