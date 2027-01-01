#ifndef AppVersion
#error AppVersion required
#endif
[Setup]
AppId={{07D23BED-B9C2-4D95-B894-9A448F499B1C}
AppName=GeoShottr
AppPublisher=GeoShottr
AppVersion={#AppVersion}
VersionInfoVersion={#NumericVersion}
VersionInfoTextVersion={#AppVersion}
VersionInfoProductTextVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\GeoShottr
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes
UninstallDisplayIcon={app}\GeoShottr.exe
SetupIconFile=..\images\GeoShottr-2.ico
WizardStyle=modern
Compression=lzma2/fast
SolidCompression=yes
OutputDir=..\artifacts
OutputBaseFilename=GeoShottr-{#AppVersion}-windows-x64-setup
#ifdef SignBuild
SignTool=signapp
SignedUninstaller=yes
#endif
CreateUninstallRegKey=RegisterInstallation
AllowNoIcons=yes
[Code]
const
  RunKey = 'Software\Microsoft\Windows\CurrentVersion\Run';

function RegisterInstallation: Boolean;
begin
  Result := ExpandConstant('{param:TestInstall|0}') <> '1';
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  AppExe, Command: String;
  ResultCode: Integer;
begin
  if CurUninstallStep <> usUninstall then Exit;

  AppExe := ExpandConstant('{app}\GeoShottr.exe');
  { Leave the login entry of a different installation alone. }
  if RegQueryStringValue(HKCU, RunKey, 'GeoShottr', Command) then
    if CompareText(RemoveQuotes(Command), AppExe) = 0 then
      if not RegDeleteValue(HKCU, RunKey, 'GeoShottr') then
        Log('Could not remove the GeoShottr login entry.');

  { Setup evaluates [UninstallRun] Check expressions during installation.
    Only ask about add-ons here, before the executable is removed. }
  if UninstallSilent then
  begin
    Log('GeoShottr: skipping the toolbar dialog during silent uninstall.');
    Exit;
  end;
  if not FileExists(AppExe) then Exit;
  Log('GeoShottr: checking for installed toolbars.');
  if not Exec(AppExe, '--remove-addons', ExpandConstant('{app}'), SW_SHOW,
              ewWaitUntilTerminated, ResultCode) then
    Log('Could not launch the toolbar dialog: ' + SysErrorMessage(ResultCode))
  else if ResultCode <> 0 then
    Log('Toolbar cleanup exited with code ' + IntToStr(ResultCode));
end;

[Files]
Source: "..\dist\GeoShottr\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion createallsubdirs
[Icons]
Name: "{autoprograms}\GeoShottr"; Filename: "{app}\GeoShottr.exe"; Check: RegisterInstallation and not WizardNoIcons
[Run]
Filename: "{app}\GeoShottr.exe"; Parameters: "--setup"; Description: "Set up GeoShottr and choose simulator add-ons"; Flags: nowait postinstall skipifsilent
