; ============================================================
; Chronoz — Script Inno Setup
; Installation pour l'utilisateur (pas besoin d'admin), menu
; Démarrer, icône Bureau et lancement au démarrage (optionnels).
; ============================================================

#define AppName "Chronoz"
#ifndef AppVersion
  #define AppVersion "1.4.5"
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
CloseApplications=force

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
Filename: "{cmd}"; Parameters: "/c set ""PYINSTALLER_RESET_ENVIRONMENT=1"" & set ""_PYI_APPLICATION_HOME_DIR="" & set ""_PYI_ARCHIVE_FILE="" & set ""_PYI_PARENT_PROCESS_LEVEL="" & set ""_MEIPASS2="" & start """" ""{app}\{#AppExe}"""; Flags: nowait runhidden; Check: WizardSilent
Filename: "{app}\{#AppExe}"; Description: "Lancer {#AppName} maintenant (puis clic droit sur son icône > Épingler à la barre des tâches)"; Flags: nowait postinstall skipifsilent

; Tes runs et records (dans %LOCALAPPDATA%\Chronoz) sont conservés à la désinstallation.

[Code]
// Mise à jour lancée depuis Chronoz : on attend que Chronoz se soit fermé tout seul
// avant d'installer (sinon l'installation s'annule car le fichier est encore utilisé).
function ChronozRunning(): Boolean;
var
  Wmi, Svc, Procs: Variant;
begin
  Result := False;
  try
    Wmi := CreateOleObject('WbemScripting.SWbemLocator');
    Svc := Wmi.ConnectServer('.', 'root\CIMV2');
    Procs := Svc.ExecQuery('SELECT ProcessId FROM Win32_Process WHERE Name = ''{#AppExe}''');
    Result := Procs.Count > 0;
  except
    Result := False;
  end;
end;

function InitializeSetup(): Boolean;
var
  i: Integer;
begin
  i := 0;
  while ChronozRunning() and (i < 40) do
  begin
    Sleep(250);
    i := i + 1;
  end;
  Result := True;
end;
