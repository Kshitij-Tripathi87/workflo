[Setup]
AppId=WorkfloManifestPilot
AppName=Workflo Pilot
AppVersion=0.1.0
DefaultDirName={localappdata}\Programs\Workflo Pilot
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\installers
OutputBaseFilename=Workflo-Setup-x64
Compression=lzma2
SolidCompression=yes
UninstallDisplayIcon={app}\Workflo.exe
[Files]
Source: "..\dist\Workflo\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
[Icons]
Name: "{autoprograms}\Workflo Pilot"; Filename: "{app}\Workflo.exe"
[Run]
Filename: "{app}\Workflo.exe"; Description: "Open Workflo Pilot"; Flags: postinstall nowait skipifsilent
