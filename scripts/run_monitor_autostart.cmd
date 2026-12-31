@echo off
rem ============================================================================
rem  Spread-monitor keep-alive launcher (Task Scheduler, no pause, ASCII only).
rem  Steps: watchdog check -> per-process guard -> relaunch only the missing ones.
rem  (2026-12-24: old guard only checked 8791; monitor could die unnoticed.
rem   Now each process is checked individually.)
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

rem --- 2) per-process guard: relaunch only the missing ones ---
tasklist /fi "imagename eq python.exe" 2>nul | findstr /i "twn_quote" >nul
if errorlevel 1 start "MDC-TWN" /min cmd /c "%PY% ..\spf-twn\twn_quote.py --root TWN >logs\mdc.log 2>&1"

tasklist /fi "imagename eq python.exe" 2>nul | findstr /i "mtwn_quote" >nul
if errorlevel 1 start "MTWN-depth" /min cmd /c "%PY% ..\spf-twn\mtwn_quote.py >logs\mtwn.log 2>&1"

tasklist /fi "imagename eq python.exe" 2>nul | findstr /i "monitor_spread" >nul
if errorlevel 1 start "spread-monitor" /min cmd /c "%PY% scripts\monitor_spread.py --daemon >logs\monitor.log 2>&1"

tasklist /fi "imagename eq python.exe" 2>nul | findstr /i "publish_dashboard_history" >nul
if errorlevel 1 start "dashboard-history" /min cmd /c "%PY% scripts\publish_dashboard_history.py --watch >logs\dashboard_history.log 2>&1"

tasklist /fi "imagename eq python.exe" 2>nul | findstr /i "telegram_bot" >nul
if errorlevel 1 start "telegram-bot" /min cmd /c "%PY% scripts\telegram_bot.py >logs\telegram_bot.log 2>&1"

rem --- 2b) live chart HTML refresh (one-shot, redraw 5-min series each keep-alive) ---
"%PY%" scripts\chart_live.py >nul 2>&1

rem --- 2c) handle Telegram inbox commands (status/help; KILL handled by bot instantly) ---
"%PY%" scripts\handle_telegram_inbox.py >nul 2>&1

netstat -ano 2>nul | findstr /c:":8791" | findstr /c:"LISTENING" >nul
if errorlevel 1 start "monitor-web-8791" /min cmd /c "%PY% -m http.server 8791 -d reports >logs\web.log 2>&1"

exit /b 0
