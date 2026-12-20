#ifndef MyAppVersion
  #define MyAppVersion "0.1.0"
#endif
#ifndef MySourceDir
  #define MySourceDir "..\dist\DualAudioMirror"
#endif

[Setup]
AppId={{B9F2E4D1-7A63-4C5E-8E91-2D4A6F1B8C30}}
AppName=Dual Audio Mirror
AppVersion={#MyAppVersion}
AppPublisher=Dual Audio Mirror Contributors
AppPublisherURL=https://github.com/thejitha-minindu/DualAudioMirror
AppSupportURL=https://github.com/thejitha-minindu/DualAudioMirror/issues
DefaultDirName={autopf}\DualAudioMirror
DefaultGroupName=Dual Audio Mirror
AllowNoIcons=yes
LicenseFile=..\LICENSE
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=DualAudioMirror-Setup-win-x64
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\DualAudioMirror.exe
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "{#MySourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Dual Audio Mirror"; Filename: "{app}\DualAudioMirror.exe"
Name: "{autodesktop}\Dual Audio Mirror"; Filename: "{app}\DualAudioMirror.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\DualAudioMirror.exe"; Description: "{cm:LaunchProgram,Dual Audio Mirror}"; Flags: nowait postinstall skipifsilent
