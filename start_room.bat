@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Run setup_windows.bat first to create the project environment.
    if not defined SHAREDROOM_NO_PAUSE pause
    exit /b 1
)
".venv\Scripts\python.exe" -m sharedroom %*
set "sharedroom_exit=%ERRORLEVEL%"
if not "%sharedroom_exit%"=="0" (
    echo SharedRoom stopped with an error. Review the message above.
    if not defined SHAREDROOM_NO_PAUSE pause
)
exit /b %sharedroom_exit%
