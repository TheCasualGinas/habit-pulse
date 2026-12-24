@echo off
setlocal
cd /d "%~dp0"

set "URL=http://127.0.0.1:8765"

:: Check if Habit Pulse server is already running on port 8765
powershell -NoProfile -Command "try { $r = Invoke-WebRequest -UseBasicParsing -Uri '%URL%/api/state' -TimeoutSec 1; exit 0 } catch { exit 1 }"
if %errorlevel% neq 0 (
    echo Starting Habit Pulse background tracker...
    start "Habit Pulse Server" /min pythonw.exe "%~dp0server.py"
    if %errorlevel% neq 0 (
        start "Habit Pulse Server" /min python.exe "%~dp0server.py"
    )
    timeout /t 2 /nobreak >nul
)

:: Open in standalone desktop app window (Edge App Mode -> Chrome App Mode -> Default Browser)
where msedge.exe >nul 2>&1
if %errorlevel% equ 0 (
    start "" msedge.exe --app=%URL% --window-size=1280,860
    exit /b 0
)

if exist "%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe" (
    start "" "%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe" --app=%URL% --window-size=1280,860
    exit /b 0
)

where chrome.exe >nul 2>&1
if %errorlevel% equ 0 (
    start "" chrome.exe --app=%URL% --window-size=1280,860
    exit /b 0
)

start "" %URL%
exit /b 0
