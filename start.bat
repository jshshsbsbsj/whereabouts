@echo off
rem WHEREABOUTS one-command start (Windows). Thin wrapper around scripts\start.py
rem Usage: start.bat [--no-browser] [--skip-install] ...
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if %ERRORLEVEL%==0 (
    py -3 scripts\start.py %*
) else (
    python scripts\start.py %*
)
set EXIT_CODE=%ERRORLEVEL%
if not %EXIT_CODE%==0 (
    echo.
    echo WHEREABOUTS failed to start ^(exit %EXIT_CODE%^). Run this for a diagnosis:
    echo     python scripts\check_env.py
    pause
)
exit /b %EXIT_CODE%
