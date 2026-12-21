@echo off
rem ============================================================================
rem  Spread-monitor keep-alive launcher (Task Scheduler, no pause, ASCII only).
rem  Steps: watchdog check -> guard (port 8791) -> relaunch 4 processes if down.
rem ============================================================================
setlocal
cd /d "%~dp0.."

set "PY=.venv\Scripts\python.exe"
set "WS=%~dp0..\..\.shioaji_env"

rem --- Shioaji sandbox env redirect (remove for non-sandbox deploy) ---
set "HOME=%WS%\home"
set "USERPROFILE=%WS%\home"
set "TMP=%WS%\tmp"
set "TEMP=%WS%\tmp"
set "LOCALAPPDATA=%WS%\localappdata"
set "APPDATA=%WS%\appdata"
if not exist "%WS%" mkdir "%WS%"
for %%d in (home tmp localappdata appdata) do if not exist "%WS%\%%d" mkdir "%WS%\%%d"

if not exist logs mkdir logs

rem --- 1) watchdog health check (alerts during trading hours only) ---
"%PY%" scripts\watchdog_spread.py 2>nul

rem --- 2) guard: if web server 8791 already listening, exit (no relaunch) ---
netstat -ano | findstr /c:":8791" | findstr /c:"LISTENING" >nul && exit /b 0

rem --- 3) relaunch 4 processes ---
start "MDC-TWN" /min cmd /c "%PY% ..\spf-twn\twn_quote.py --root TWN >logs\mdc.log 2>&1"
start "MTWN-depth" /min cmd /c "%PY% ..\spf-twn\mtwn_quote.py >logs\mtwn.log 2>&1"
start "spread-monitor" /min cmd /c "%PY% scripts\monitor_spread.py --daemon >logs\monitor.log 2>&1"
start "monitor-web-8791" /min cmd /c "%PY% -m http.server 8791 -d reports >logs\web.log 2>&1"
start "dashboard-history" /min cmd /c "%PY% scripts\publish_dashboard_history.py --watch >logs\dashboard_history.log 2>&1"

exit /b 0
