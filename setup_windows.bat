@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto install
for %%V in (3.14 3.13 3.12 3.11) do (
    py -%%V -c "import sys; sys.exit(not ((3,11) <= sys.version_info[:2] < (3,15)))" >nul 2>&1
    if not errorlevel 1 (
        py -%%V -m venv .venv
        if errorlevel 1 goto failed
        goto install
    )
)
py -3 -c "import sys; sys.exit(not ((3,11) <= sys.version_info[:2] < (3,15)))" >nul 2>&1
if not errorlevel 1 (
    py -3 -m venv .venv
    if errorlevel 1 goto failed
    goto install
)
python -c "import sys; sys.exit(not ((3,11) <= sys.version_info[:2] < (3,15)))" >nul 2>&1
if errorlevel 1 (
    echo Install Python 3.11 through 3.14 from python.org, then run this file again.
    goto failed
)
python -m venv .venv
if errorlevel 1 goto failed
:install
".venv\Scripts\python.exe" -m pip install -e ".[dev]"
if errorlevel 1 goto failed
echo.
echo Setup complete. Double-click start_room.bat to open your local room.
if not defined SHAREDROOM_NO_PAUSE pause
exit /b 0
:failed
echo Setup failed. Review the message above.
if not defined SHAREDROOM_NO_PAUSE pause
exit /b 1
