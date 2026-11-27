@echo off
setlocal
cd /d "%~dp0"
title FocusEase v1.0.2 - Guided Mentor and EmotiBit
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 launcher.py
) else (
    python launcher.py
)
if errorlevel 1 (
    echo.
    echo Check the error above. Press any key to close.
    pause >nul
)
endlocal
