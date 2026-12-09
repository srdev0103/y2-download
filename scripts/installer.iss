; Inno Setup script for the Windows installer. Used by scripts\build_windows.bat.
; Installs for the current user only, so no administrator rights are needed.
#define AppName "Y2"
#define AppVersion "1.1.0"

[Setup]
; Same AppId as when the app was called "Y2 Downloader", so this replaces that install.
AppId={{8F1C3A52-5B0E-4E7B-9C61-2D7A1F0E4B21}
AppName={#AppName}
AppVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\{#AppName}
UsePreviousAppDir=no
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=Y2-Setup
UninstallDisplayIcon={app}\{#AppName}.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[InstallDelete]
; Up to 1.0 the app was called "Y2 Downloader": remove that copy and its shortcuts.
Type: filesandordirs; Name: "{localappdata}\Programs\Y2 Downloader"
Type: files; Name: "{autoprograms}\Y2 Downloader.lnk"
Type: files; Name: "{autodesktop}\Y2 Downloader.lnk"

[Files]
Source: "..\dist\{#AppName}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppName}.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppName}.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppName}.exe"; Description: "Open {#AppName}"; Flags: nowait postinstall skipifsilent
