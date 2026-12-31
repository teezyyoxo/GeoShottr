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
function RegisterInstallation: Boolean;
begin
  Result := ExpandConstant('{param:TestInstall|0}') <> '1';
end;
[Files]
Source: "..\dist\GeoShottr\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion createallsubdirs
[Icons]
Name: "{autoprograms}\GeoShottr"; Filename: "{app}\GeoShottr.exe"
[Run]
Filename: "{app}\GeoShottr.exe"; Parameters: "--setup"; Description: "Set up GeoShottr and choose simulator add-ons"; Flags: nowait postinstall skipifsilent
[UninstallRun]
Filename: "{app}\GeoShottr.exe"; Parameters: "--remove-addons"; RunOnceId: "RemovePanels"; Flags: waituntilterminated; Check: not UninstallSilent
