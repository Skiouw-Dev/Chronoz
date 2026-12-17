@echo off
chcp 65001 >nul
title Chronoz - Creation du .exe et de l'installateur
echo ============================================================
echo   Chronoz - Creation de Chronoz.exe et Chronoz-Setup.exe
echo ============================================================
echo.
cd /d "%~dp0"

echo [1/4] Recherche de Python...
set "PY="
py -3 --version >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if not defined PY (
    python --version >nul 2>nul
    if not errorlevel 1 set "PY=python"
)
if not defined PY (
    echo [!] Python introuvable. Installe-le depuis python.org en cochant "Add python.exe to PATH".
    start https://www.python.org/downloads/
    pause
    exit /b 1
)
echo       Python trouve : %PY%

echo [2/4] Installation de PyInstaller et pywebview...
%PY% -m pip install --upgrade --quiet --disable-pip-version-check pyinstaller pywebview
if errorlevel 1 (
    echo [!] Echec de l'installation. Verifie ta connexion internet.
    pause
    exit /b 1
)

echo [3/4] Compilation de Chronoz.exe (1 a 3 minutes)...
%PY% -m PyInstaller --noconfirm --onefile --noconsole --name Chronoz --icon chronoz.ico ^
  --add-data "ui_speedrun.html;." --add-data "ui_mini.html;." --add-data "version.txt;." --add-data "donjons.json;." --add-data "stele_sublis.json;." --add-data "chronoz.ico;." ^
  --collect-all webview --collect-all clr_loader --collect-all pythonnet --hidden-import clr ^
  wakfu_chrono_donjons.py
if not exist dist\Chronoz.exe (
    echo.
    echo [!] La compilation a echoue. Lis le message d'erreur ci-dessus.
    pause
    exit /b 1
)
move /y dist\Chronoz.exe . >nul
rmdir /s /q build dist >nul 2>nul
del /q Chronoz.spec >nul 2>nul
echo       Chronoz.exe cree.

echo [4/4] Creation de l'installateur (Inno Setup)...
set "ISCC="
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if exist "%LocalAppData%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LocalAppData%\Programs\Inno Setup 6\ISCC.exe"
if not defined ISCC (
    echo       Inno Setup absent : installation via winget...
    winget install --id JRSoftware.InnoSetup -e --silent --accept-package-agreements --accept-source-agreements
    if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
    if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
    if exist "%LocalAppData%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LocalAppData%\Programs\Inno Setup 6\ISCC.exe"
)
if not defined ISCC (
    echo [!] Inno Setup introuvable : seul Chronoz.exe a ete cree ^(il marche sans installation^).
    pause
    exit /b 0
)
set /p APPVER=<version.txt
"%ISCC%" /Q /DAppVersion=%APPVER% installer.iss
if not exist Chronoz-Setup.exe (
    echo [!] La creation de l'installateur a echoue. Chronoz.exe reste utilisable seul.
    pause
    exit /b 1
)

echo.
echo ============================================================
echo   Termine !
echo   - Chronoz.exe        : l'outil seul (double-clic pour lancer)
echo   - Chronoz-Setup.exe  : l'installateur (icone Bureau, menu Demarrer...)
echo ============================================================
pause
