@echo off
set "INSTALL_DIR=%LOCALAPPDATA%\Livin"
set "BACKEND_DIR=%INSTALL_DIR%\backend"
set "BIN_DIR=%INSTALL_DIR%\bin"
mkdir "%BACKEND_DIR%" 2>nul
mkdir "%BIN_DIR%" 2>nul
xcopy "%~dp0*" "%BACKEND_DIR%\" /E /I /Y
cd /d "%BACKEND_DIR%"
py -m venv .venv
if errorlevel 1 exit /b 1
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 exit /b 1
if exist "telegram\requirements.txt" (
    ".venv\Scripts\python.exe" -m pip install -r telegram\requirements.txt
)
(
echo @echo off
echo cd /d "%BACKEND_DIR%"
echo "%BACKEND_DIR%\.venv\Scripts\python.exe" interface.py %%*
) > "%BIN_DIR%\livin.cmd"
powershell -NoProfile -Command "$p=[Environment]::GetEnvironmentVariable('Path','User'); if (($p -split ';') -notcontains '%BIN_DIR%') { [Environment]::SetEnvironmentVariable('Path',($p+';%BIN_DIR%'),'User') }"
echo Livin installed successfully.
echo Close and reopen your terminal, then type livin.
pause