; Inno Setup Script for Sharby
; Generates a single SharbySetup.exe installer

#define MyAppName "Sharby"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "Sharby"
#define MyAppURL "https://github.com/sharby"
#define MyAppExeName "Sharby.exe"

[Setup]
AppId={{A3F2B1C4-8D7E-4F6A-9B3C-1E5D2A7F8C09}}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir=installer_output
OutputBaseFilename=SharbySetup
SetupIconFile=sharby.ico
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=admin
UninstallDisplayIcon={app}\{#MyAppExeName}
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "startup"; Description: "Start Sharby with Windows"; GroupDescription: "System:"; Flags: unchecked
Name: "firewall"; Description: "Add Windows Firewall exception (required for networking)"; GroupDescription: "Network:"; Flags: checked

[Files]
Source: "dist\Sharby\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Registry]
; Auto-start on login (optional task)
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "Sharby"; ValueData: """{app}\{#MyAppExeName}"""; Flags: uninsdeletevalue; Tasks: startup

[Run]
; Add firewall rule
Filename: "netsh"; Parameters: "advfirewall firewall add rule name=""Sharby"" dir=in action=allow protocol=TCP localport=24800 program=""{app}\{#MyAppExeName}"""; Flags: runhidden waituntilterminated; Tasks: firewall
Filename: "netsh"; Parameters: "advfirewall firewall add rule name=""Sharby UDP"" dir=in action=allow protocol=UDP localport=24800 program=""{app}\{#MyAppExeName}"""; Flags: runhidden waituntilterminated; Tasks: firewall
; Launch after install  
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
; Remove firewall rules on uninstall
Filename: "netsh"; Parameters: "advfirewall firewall delete rule name=""Sharby"""; Flags: runhidden
Filename: "netsh"; Parameters: "advfirewall firewall delete rule name=""Sharby UDP"""; Flags: runhidden

[Code]
// Kill running Sharby before install/uninstall
procedure KillSharby();
var
  ResultCode: Integer;
begin
  Exec('taskkill', '/F /IM Sharby.exe', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssInstall then
    KillSharby();
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
    KillSharby();
end;
