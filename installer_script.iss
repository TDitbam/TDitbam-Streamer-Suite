#define MyAppName "TDitbam Streamer Suite"
#define MyAppVersion "3.15.1"
#define MyAppPublisher "Tditbam"
#define MyAppURL "https://github.com/TDitbam/TDitbam-Streamer-Suite"
#define MyAppExeName "StreamerSuite.exe"
; Folder with the PyInstaller build; override with ISCC /DAppDistDir=...
#ifndef AppDistDir
  #define AppDistDir "dist\StreamerSuite"
#endif

[Setup]
AppId={{D3D3A6A0-9E1D-4F1B-9D8F-B9E3A5A0A1E0}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}
VersionInfoVersion={#MyAppVersion}.0
VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription={#MyAppName} Setup
VersionInfoProductName={#MyAppName}
VersionInfoProductVersion={#MyAppVersion}
DefaultDirName={autopf}\{#MyAppName}
DisableProgramGroupPage=yes
SetupIconFile=icon.ico
OutputDir=installer
OutputBaseFilename=TDitbam-Streamer-Suite-Setup-v{#MyAppVersion}
Compression=lzma
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=admin
; Install for all users under Program Files (also installs the VB-CABLE driver).
PrivilegesRequiredOverridesAllowed=
; The PyInstaller build is 64-bit, so install it under Program Files, not (x86).
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
; Third-party notices (VB-CABLE donationware notice, scrcpy/ADB licenses).
InfoBeforeFile=THIRD_PARTY_NOTICES.txt

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "thai"; MessagesFile: "compiler:Languages\Thai.isl"

[Types]
Name: "full"; Description: "Full installation (Mobile Microphone ready)"
Name: "custom"; Description: "Custom installation"; Flags: iscustom

[Components]
Name: "main"; Description: "TDitbam Streamer Suite"; Types: full custom; Flags: fixed
Name: "mobiletools"; Description: "ADB and scrcpy (Mobile Microphone, Apache 2.0)"; Types: full

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
; Shown (and checked) only when VB-CABLE is not installed yet. Never uninstalled with Streamer Suite.
Name: "vbcable"; Description: "Install VB-CABLE Virtual Audio Driver by VB-Audio Software (donationware, www.vb-cable.com)"; GroupDescription: "Mobile Microphone:"; Check: not VbCableInstalled

[Files]
Source: "{#AppDistDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Components: main
Source: "THIRD_PARTY_NOTICES.txt"; DestDir: "{app}"; Flags: ignoreversion; Components: main
; Official, unmodified third-party packages fetched by tools\fetch_third_party.py (SHA-256 pinned).
Source: "third_party\scrcpy\*"; DestDir: "{app}\third_party\scrcpy"; Flags: ignoreversion recursesubdirs; Components: mobiletools
Source: "third_party\vbcable\*"; DestDir: "{app}\third_party\vbcable"; Flags: ignoreversion; Components: main
Source: "third_party\denoise\*"; DestDir: "{app}\third_party\denoise"; Flags: ignoreversion recursesubdirs; Components: main

[InstallDelete]
; The bundled Python libraries change between releases (3.9.0 moved the UI to
; Qt Quick): remove the previous support folder so no stale modules are mixed
; with the new ones. User settings live in %APPDATA% and are not touched.
Type: filesandordirs; Name: "{app}\parts"

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\third_party\vbcable\VBCABLE_Setup_x64.exe"; Parameters: "-i -h"; WorkingDir: "{app}\third_party\vbcable"; StatusMsg: "Installing VB-CABLE Virtual Audio Driver (VB-Audio Software)..."; Tasks: vbcable; Flags: waituntilterminated; Check: VbCableSignatureOk; AfterInstall: VbCableAfterInstall
; StreamerSuite.exe starts as a normal user and asks for admin rights only when
; a feature needs them, so launch it as the original (non-elevated) user.
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent runasoriginaluser

[UninstallRun]
; These tasks start StreamerSuite.exe, so they go away with it.
Filename: "{sys}\schtasks.exe"; Parameters: "/delete /tn TDitbam_FreeRam /f"; Flags: runhidden; RunOnceId: "FreeRamTask"
Filename: "{sys}\schtasks.exe"; Parameters: "/delete /tn TDitbam_AutoCleanup /f"; Flags: runhidden; RunOnceId: "AutoCleanupTask"

[Dirs]
Name: "{app}\logs"
Name: "{app}\msg_queue"
Name: "{app}\temp_audio"

[Code]
var
  VbCableRan: Boolean;

{ Close Streamer Suite and the adb/scrcpy it started before files are replaced
  or removed. adb's background server does not always react to the Restart
  Manager, so it is stopped explicitly: first politely (adb kill-server), then
  with taskkill. Only processes running from the install folder are killed, so
  adb from other tools (Android Studio, platform-tools) keeps running. }
procedure StopAppProcesses;
var
  ResultCode: Integer;
  AppDir, Adb, Command: String;
begin
  AppDir := ExpandConstant('{app}');
  Adb := AppDir + '\third_party\scrcpy\adb.exe';
  if FileExists(Adb) then
    Exec(Adb, 'kill-server', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /T /IM {#MyAppExeName}', '', SW_HIDE,
    ewWaitUntilTerminated, ResultCode);
  if DirExists(AppDir) then
  begin
    Command := '-NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "$d = ''' + AppDir + '\''; ' +
      'Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -and ' +
      '$_.ExecutablePath.StartsWith($d, [StringComparison]::OrdinalIgnoreCase) } | ' +
      'ForEach-Object { & taskkill.exe /F /T /PID $_.ProcessId | Out-Null }"';
    Exec('powershell.exe', Command, '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  end;
  { Give Windows a moment to release the file handles. }
  Sleep(500);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  StopAppProcesses;
  Result := '';
end;

function InitializeUninstall(): Boolean;
begin
  StopAppProcesses;
  Result := True;
end;

function VbCableInstalled: Boolean;
begin
  Result := RegKeyExists(HKLM64, 'SYSTEM\CurrentControlSet\Services\VBAudioVACMME');
end;

{ Run the VB-Audio setup only when Windows reports a valid signature from VB-Audio. }
function VbCableSignatureOk: Boolean;
var
  ResultCode: Integer;
  Setup, OutFile, Command: String;
  Output: AnsiString;
begin
  Result := False;
  Setup := ExpandConstant('{app}\third_party\vbcable\VBCABLE_Setup_x64.exe');
  OutFile := ExpandConstant('{tmp}\vbcable-signature.txt');
  Command := '-NoProfile -NonInteractive -Command "$s = Get-AuthenticodeSignature -LiteralPath ''' + Setup +
    '''; Set-Content -LiteralPath ''' + OutFile + ''' -Value ($s.Status.ToString() + ''|'' + $s.SignerCertificate.Subject)"';
  if Exec('powershell.exe', Command, '', SW_HIDE, ewWaitUntilTerminated, ResultCode) and
     LoadStringFromFile(OutFile, Output) then
    Result := (Pos('Valid|', String(Output)) = 1) and (Pos('BUREL VINCENT', Uppercase(String(Output))) > 0);
  if not Result then
    SuppressibleMsgBox('VB-CABLE was not installed: the VB-Audio setup failed the digital signature check.' + #13#10 +
      'Download VB-CABLE from https://vb-audio.com/Cable/ or use Install VB-CABLE in Mobile Microphone.',
      mbError, MB_OK, IDOK);
end;

procedure VbCableAfterInstall;
begin
  VbCableRan := True;
  if not VbCableInstalled then
    SuppressibleMsgBox('VB-CABLE installation did not complete.' + #13#10 +
      'Approve the Windows Security driver prompt and try again from Mobile Microphone > Install VB-CABLE.',
      mbError, MB_OK, IDOK);
end;

{ VB-Audio requires a restart to finish installing the driver; Setup asks the user. }
function NeedRestart: Boolean;
begin
  Result := VbCableRan and VbCableInstalled;
end;
