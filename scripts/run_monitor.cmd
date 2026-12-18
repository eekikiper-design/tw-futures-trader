@echo off
rem ============================================================================
rem  價差監控一鍵啟動（24 小時）
rem  ---------------------------------------------------------------------------
rem  啟動四個長駐程序：
rem    1. MDC 富台指報價橋接  (spf-twn\twn_quote.py --root TWN)
rem    2. 價差監控 daemon      (monitor_spread.py --daemon → 寫 spread_signal.json)
rem    3. 監控網頁 8791       (http.server → txf_vs_twn_live.html)
rem    4. 看板歷史發布        (dashboard_history.json；唯讀監控 CSV)
rem
rem  網頁：http://127.0.0.1:8791/sgx/txf_vs_twn_live.html
rem  停止：關閉對應程序的視窗。請勿批次停止其他 Python 程序。
rem  ---------------------------------------------------------------------------
rem  注意：
rem   - Shioaji 在 DSH 沙箱內會因寫 %LOCALAPPDATA% 被拒而登入失敗（存取被拒），
rem     故把 HOME/USERPROFILE/TMP/TEMP/LOCALAPPDATA/APPDATA 指到 workspace。
rem     「正式部署（非沙箱）」可整段刪除，Shioaji 會正常寫系統目錄。
rem   - 前置：spf-twn 資料夾需在 repo 上一層（含 config.json 已填 host/user/pwd）。
rem ============================================================================
setlocal
cd /d "%~dp0.."

set "PY=.venv\Scripts\python.exe"
set "WS=%~dp0..\..\.shioaji_env"

rem --- Shioaji 沙箱 env 重導（正式部署可刪）---
set "HOME=%WS%\home"
set "USERPROFILE=%WS%\home"
set "TMP=%WS%\tmp"
set "TEMP=%WS%\tmp"
set "LOCALAPPDATA=%WS%\localappdata"
set "APPDATA=%WS%\appdata"
if not exist "%WS%" mkdir "%WS%"
for %%d in (home tmp localappdata appdata) do if not exist "%WS%\%%d" mkdir "%WS%\%%d"

if not exist logs mkdir logs

rem --- 長駐程序（各自視窗 + 各自 log）---
start "MDC-富台指報價" /min cmd /c "%PY% ..\spf-twn\twn_quote.py --root TWN >logs\mdc.log 2>&1"
start "價差監控"        /min cmd /c "%PY% scripts\monitor_spread.py --daemon >logs\monitor.log 2>&1"
start "監控網頁-8791"   /min cmd /c "%PY% -m http.server 8791 -d reports >logs\web.log 2>&1"
start "看板歷史發布"    /min cmd /c "%PY% scripts\publish_dashboard_history.py --watch >logs\dashboard_history.log 2>&1"

echo.
echo  已啟動四個程序（各開一個最小化視窗，log 寫入 logs\）：
echo     MDC 富台指報價      -^> logs\mdc.log
echo     價差監控 daemon     -^> logs\monitor.log
echo     監控網頁 8791       -^> logs\web.log
echo     看板歷史發布        -^> logs\dashboard_history.log
echo.
echo   網頁： http://127.0.0.1:8791/sgx/txf_vs_twn_live.html
echo   停止：關閉對應程序的視窗
echo.
pause
