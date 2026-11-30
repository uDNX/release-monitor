@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title Gerando o instalador do Monitor de Releases

set "SRC=monitor_releases_gui.py"
if not exist "%SRC%" set "SRC=monitor_releases_gui_1.py"
if not exist "%SRC%" goto :semscript
if not exist "icon.ico" goto :semicone
if not exist "installer.iss" goto :semiss

rem ---- acha o Python (prefere 3.13/3.12/3.11)
set "PY="
for %%V in (3.13 3.12 3.11) do if not defined PY py -%%V --version >nul 2>&1 && set "PY=py -%%V"
if not defined PY python --version >nul 2>&1 && set "PY=python"
if not defined PY goto :sempython
%PY% -m pip --version >nul 2>&1 || %PY% -m ensurepip --upgrade >nul 2>&1
%PY% -m pip --version >nul 2>&1 || goto :sempip

echo ==== 1/3 Preparando o PyInstaller ====
%PY% -m pip install --upgrade pyinstaller || goto :erro

echo.
echo ==== 2/3 Gerando o app (1 a 2 minutos) ====
%PY% -m PyInstaller --noconfirm --clean --onefile --windowed --name "Monitor de Releases" --icon "icon.ico" "%SRC%" || goto :erro
if not exist "dist\Monitor de Releases.exe" goto :erro

echo.
echo ==== 3/3 Montando o instalador ====
call :acharinno
if not defined ISCC echo Inno Setup nao encontrado. Tentando instalar com o winget...
if not defined ISCC winget install --id JRSoftware.InnoSetup -e --accept-source-agreements --accept-package-agreements
if not defined ISCC call :acharinno
if not defined ISCC goto :seminno
"%ISCC%" installer.iss || goto :erro

echo.
echo Pronto! O instalador esta em:
echo   %~dp0installer_output
explorer "%~dp0installer_output"
pause
exit /b 0

:acharinno
set "ISCC="
for %%P in ("%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" "%ProgramFiles%\Inno Setup 6\ISCC.exe" "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe") do if exist %%P set "ISCC=%%~P"
exit /b 0

:semscript
echo Nao encontrei o monitor_releases_gui.py nesta pasta.
goto :erro
:semicone
echo Nao encontrei o icon.ico nesta pasta.
goto :erro
:semiss
echo Nao encontrei o installer.iss nesta pasta.
goto :erro
:sempython
echo Python nao encontrado. Instale o Python 3.12 em python.org e marque "Add python.exe to PATH".
goto :erro
:sempip
echo Este Python esta sem o pip. Instale o Python 3.12 em python.org (com "Add python.exe to PATH" e pip marcado).
goto :erro
:seminno
echo.
echo Nao consegui instalar o Inno Setup sozinho. Baixe e instale em https://jrsoftware.org/isdl.php
echo (versao 6.3 ou mais nova) e rode este arquivo de novo.
goto :erro
:erro
echo.
echo Algo deu errado. Copie a mensagem acima e me envie.
pause
exit /b 1
