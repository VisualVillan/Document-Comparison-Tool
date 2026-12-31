@echo off
title Thesis Version Compare
cd /d "%~dp0"

rem Find a usable Python (official launcher first, then whatever is on PATH)
set "PY="
where py >nul 2>&1 && set "PY=py -3"
if not defined PY (
  where python >nul 2>&1 && set "PY=python"
)

if not defined PY (
  echo.
  echo   Python was not found on this computer.
  echo   Install it from https://www.python.org/downloads/  ^(tick "Add to PATH"^)
  echo.
  pause
  exit /b 1
)

echo.
echo   Starting the comparer... it will open in your browser.
echo   Keep this window open while you use it.
echo.
%PY% app.py
pause
