@echo off
setlocal EnableExtensions
rem ============================================================
rem  Dokkaebi - one-command control for the local stack
rem
rem    dokkaebi.bat start     start gateway + worker + dashboard
rem    dokkaebi.bat stop      stop everything
rem    dokkaebi.bat restart   stop, then start
rem    dokkaebi.bat status    what is running
rem
rem  Logs:  api-server.log  worker.log  .next-server.log
rem  Note:  works from double-click or console; project path
rem         must not contain spaces (standard start-quoting).
rem ============================================================
cd /d "%~dp0"

set "PY=%~dp0.venv\Scripts\python.exe"
if /I "%~1"=="" goto usage
if /I "%~1"=="start" goto start
if /I "%~1"=="stop" goto stop
if /I "%~1"=="restart" goto restart
if /I "%~1"=="status" goto status
goto usage

rem ---------------- helpers ----------------
rem Sets ERRORLEVEL 0 if any dokkaebi process is running, 1 if not.
:is_running
powershell.exe -NoProfile -Command "$f = { ($_.Name -eq 'python.exe' -or $_.Name -eq 'node.exe' -or $_.Name -eq 'nohup.exe') -and ($_.CommandLine -like '*m server.main*' -or $_.CommandLine -like '*m worker.main*' -or $_.CommandLine -like '*standalone/server.js*' -or $_.CommandLine -like '*standalone\server.js*') }; $n = @(Get-CimInstance Win32_Process | Where-Object $f).Count; if ($n -gt 0) { exit 0 } else { exit 1 }"
exit /b %ERRORLEVEL%

rem ---------------- stop ----------------
:stop
call :is_running
if errorlevel 1 (
    echo Nothing to stop - dokkaebi is not running.
    exit /b 0
)
echo Stopping dokkaebi ...
powershell.exe -NoProfile -Command "$f = { ($_.Name -eq 'python.exe' -or $_.Name -eq 'node.exe' -or $_.Name -eq 'nohup.exe') -and ($_.CommandLine -like '*m server.main*' -or $_.CommandLine -like '*m worker.main*' -or $_.CommandLine -like '*standalone/server.js*' -or $_.CommandLine -like '*standalone\server.js*') }; $p = @(Get-CimInstance Win32_Process | Where-Object $f); $p | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }; Write-Output ('stopped ' + $p.Count + ' process(es)')"
rem  (ping = delay; timeout.exe misbehaves when stdin is redirected)
%SystemRoot%\System32\ping.exe -n 3 127.0.0.1 >nul
netstat -ano | findstr /R "LISTENING" | findstr ":8100 :3000"
if errorlevel 1 (
    echo dokkaebi is stopped - ports 8100/3000 are free.
    exit /b 0
)
echo WARNING: something is still listening on 8100/3000:
exit /b 1

rem ---------------- start ----------------
:start
if not exist "%PY%" (
    echo ERROR: %PY% not found - is the .venv present?
    exit /b 1
)
if not exist "web\.next\standalone\server.js" (
    echo ERROR: web build not found. Run "npm run build" in web\ first.
    exit /b 1
)
call :is_running
if not errorlevel 1 (
    echo Dokkaebi is already running. Use "dokkaebi.bat restart" to restart it.
    exit /b 1
)

rem -- environment shared by gateway + worker
set "ROOT=%~dp0"
set "ROOT=%ROOT:\=/%"
set "PYTHONPATH=%~dp0"
set "DOKKAEBI_DATABASE_URL=sqlite:///%ROOT%dokkaebi.db"

echo Starting gateway on :8100 ...
start "dokkaebi-gateway" /min cmd /c ""%PY%" -m server.main > api-server.log 2>&1"

echo Starting worker ...
start "dokkaebi-worker" /min cmd /c ""%PY%" -m worker.main > worker.log 2>&1"

rem -- dashboard: re-stage static assets if the standalone copy is missing
echo Staging web assets ...
if not exist "web\.next\standalone\.next\static" (
    xcopy /E /I /Y /Q "web\.next\static" "web\.next\standalone\.next\static" >nul
    if exist "web\public" xcopy /E /I /Y /Q "web\public" "web\.next\standalone\public" >nul
)
cd /d "%~dp0web"
set PORT=3000
set HOSTNAME=127.0.0.1
start "dokkaebi-web" /min cmd /c "node .next\standalone\server.js > ..\.next-server.log 2>&1"
cd /d "%~dp0"
set PORT=
set HOSTNAME=

%SystemRoot%\System32\ping.exe -n 5 127.0.0.1 >nul
echo Verifying ...
curl.exe -s -o NUL -w "  gateway   http://localhost:8100  HTTP %%{http_code}\r\n" http://localhost:8100/docs
curl.exe -s -o NUL -w "  dashboard http://localhost:3000  HTTP %%{http_code}\r\n" http://localhost:3000/
echo Done. Opening dashboard ...
start "" http://localhost:3000
exit /b 0

rem ---------------- restart ----------------
:restart
call :stop
if errorlevel 1 exit /b 1
call :start
exit /b %ERRORLEVEL%

rem ---------------- status ----------------
:status
call :is_running
if errorlevel 1 (
    echo Dokkaebi: NOT RUNNING
    exit /b 1
)
echo Dokkaebi: RUNNING
netstat -ano | findstr /R "LISTENING" | findstr ":8100 :3000"
exit /b 0

:usage
echo Usage: dokkaebi.bat ^<start^> ^<stop^> ^<restart^> ^<status^>
exit /b 1
