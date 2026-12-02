; Nerd installer (Inno Setup 6). Built by build.ps1:  ISCC /DAppVersion=1.0.0 installer.iss
; Installs for the current user only, so it never needs admin rights.
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{8C1B2E57-4F0E-4C55-9A57-1E5D3B9F2A11}
AppName=Nerd
AppVersion={#AppVersion}
AppVerName=Nerd {#AppVersion}
AppPublisher=NowfaL1N
AppPublisherURL=https://github.com/NowfaL1N/ai-voice-assistant
AppSupportURL=https://github.com/NowfaL1N/ai-voice-assistant/issues
AppCopyright=Copyright (C) 2026 NowfaL1N. GPL-3.0.
DefaultDirName={localappdata}\Programs\Nerd
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
OutputDir=dist
OutputBaseFilename=NerdSetup-{#AppVersion}
SetupIconFile=assets\nerd.ico
UninstallDisplayIcon={app}\Nerd.exe
UninstallDisplayName=Nerd voice assistant
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
AppMutex=Local\NerdVoiceAssistantApp
CloseApplications=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763

[Tasks]
Name: "startup"; Description: "Start Nerd when I sign in to Windows (it waits quietly in the tray)"
Name: "desktopicon"; Description: "Add a desktop shortcut"; Flags: unchecked

[Files]
Source: "dist\Nerd\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion createallsubdirs
Source: "LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion
Source: "THIRD-PARTY-NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{userprograms}\Nerd"; Filename: "{app}\Nerd.exe"; Comment: "Say ""nerd wake up"""
Name: "{userdesktop}\Nerd"; Filename: "{app}\Nerd.exe"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "Nerd"; ValueData: """{app}\Nerd.exe"" --background"; Tasks: startup

[Run]
Filename: "{app}\Nerd.exe"; Description: "Open Nerd now"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/im Nerd.exe /f"; Flags: runhidden; RunOnceId: "StopNerd"

[UninstallDelete]
Type: filesandordirs; Name: "{app}"

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
    { Nerd's Settings page can also turn start-at-sign-in on, so always remove it }
    RegDeleteValue(HKEY_CURRENT_USER, 'Software\Microsoft\Windows\CurrentVersion\Run', 'Nerd');
  if CurUninstallStep = usPostUninstall then
    if SuppressibleMsgBox('Also delete your Nerd commands, settings, memory and downloaded speech models?',
                          mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
    begin
      DelTree(ExpandConstant('{userappdata}\Nerd'), True, True, True);
      DelTree(ExpandConstant('{localappdata}\Nerd'), True, True, True);
    end;
end;
