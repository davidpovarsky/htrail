; One file for a person to open. It unpacks Pureline where only administrators can write and lets it install itself,
; so installing by hand and updating go the same way (Setup.cs). Built by release.ps1 with Inno Setup.
[Setup]
AppId=Pureline
AppName=Pureline
AppVersion={#Version}
AppPublisher=Pureline
CreateAppDir=no
Uninstallable=no
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.19041
WizardStyle=modern
CloseApplications=no
Compression=lzma2
SolidCompression=yes
OutputDir={#Out}
OutputBaseFilename=Pureline-Setup

[Languages]
Name: "he"; MessagesFile: "compiler:Languages\Hebrew.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
he.Open=פתיחת Pureline
en.Open=Open Pureline
he.Failed=ההתקנה לא הושלמה. אפשר להפעיל את המחשב מחדש ולנסות שוב.
en.Failed=The installation did not finish. Restart the PC and try again.

[Files]
Source: "{#App}\*"; DestDir: "{tmp}\Pureline"; Flags: recursesubdirs
#ifdef Package
Source: "{#Package}"; DestDir: "{tmp}"; DestName: "package.zip"; Flags: nocompression
Source: "{#Out}\latest.json"; DestDir: "{tmp}"
#endif

[Run]
Filename: "{commonprograms}\Pureline.lnk"; Description: "{cm:Open}"; Flags: postinstall shellexec nowait skipifsilent runasoriginaluser

[Code]
var Failed: Boolean;

procedure CurStepChanged(Step: TSetupStep);
var Code: Integer;
begin
  if Step <> ssPostInstall then Exit;
  Failed := (not Exec(ExpandConstant('{tmp}\Pureline\Pureline.exe'), '--install', '', SW_HIDE, ewWaitUntilTerminated, Code)) or (Code <> 0);
  if Failed then SuppressibleMsgBox(CustomMessage('Failed'), mbError, MB_OK, IDOK);
end;

function GetCustomSetupExitCode: Integer;
begin
  if Failed then Result := 1 else Result := 0;
end;
