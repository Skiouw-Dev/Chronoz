; ============================================================
; Chronoz — Script Inno Setup
; Installation pour l'utilisateur (pas besoin d'admin), menu
; Démarrer, icône Bureau et lancement au démarrage (optionnels).
; ============================================================

#define AppName "Chronoz"
#ifndef AppVersion
  #define AppVersion "1.2.1"
#endif
#define AppExe "Chronoz.exe"
#define AppUserModel "Skiouw.Chronoz"

[Setup]
AppId={{6C1E3A52-7B0D-4F1E-9A3C-71A0C0FFEE03}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Skiouw
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
UninstallDisplayIcon={app}\{#AppExe}
OutputDir=.
OutputBaseFilename=Chronoz-Setup
SetupIconFile=chronoz.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Languages]
Name: "french"; MessagesFile: "compiler:Languages\French.isl"

[Tasks]
Name: "desktopicon"; Description: "Créer une icône sur le Bureau"; GroupDescription: "Raccourcis :"
Name: "startup"; Description: "Lancer {#AppName} au démarrage de Windows"; GroupDescription: "Options :"; Flags: unchecked

[Files]
Source: "{#AppExe}"; DestDir: "{app}"; Flags: ignoreversion
Source: "LISEZMOI.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"; AppUserModelID: "{#AppUserModel}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; AppUserModelID: "{#AppUserModel}"; Tasks: desktopicon
Name: "{userstartup}\{#AppName}"; Filename: "{app}\{#AppExe}"; AppUserModelID: "{#AppUserModel}"; Tasks: startup

[Run]
; Après une mise à jour silencieuse (lancée depuis Chronoz), on relance l'application
Filename: "{app}\{#AppExe}"; Flags: nowait; Check: WizardSilent
Filename: "{app}\{#AppExe}"; Description: "Lancer {#AppName} maintenant (puis clic droit sur son icône > Épingler à la barre des tâches)"; Flags: nowait postinstall skipifsilent

; Tes runs et records (dans %LOCALAPPDATA%\Chronoz) sont conservés à la désinstallation.
