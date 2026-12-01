@echo off
setlocal
set "action=-OneClick"
if "%~1"=="" goto launch
if /i "%~1"=="replace" set "action=-ReplaceToken"
if /i "%~1"=="forget" set "action=-ForgetToken"
if "%action%"=="-OneClick" goto usage
:launch
if "%action%"=="-OneClick" if not exist "%~dp0.venv\Scripts\python.exe" (
    echo Desktop start needs the checkout-local .venv. See docs\upstox-cash-research.md for first-time setup.
    pause
    exit /b 1
)
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start_upstox_research.ps1" %action%
set "result=%ERRORLEVEL%"
if not "%result%"=="0" pause
exit /b %result%
:usage
echo Double-click to start, or use Start-SignalRoom.cmd replace or forget. Do not pass a token as an argument.
exit /b 2
