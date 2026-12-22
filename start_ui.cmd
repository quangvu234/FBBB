@echo off
setlocal
cd /d "%~dp0"
if errorlevel 1 exit /b 1
if not exist ".venv\Scripts\python.exe" (
  echo Python environment not found. Please follow README.md first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -X utf8 -B main.py web --open %*
set "FBCOLLECTOR_EXIT_CODE=%ERRORLEVEL%"
echo.
if not "%FBCOLLECTOR_EXIT_CODE%"=="0" (
  echo Launcher exited with error code %FBCOLLECTOR_EXIT_CODE%.
) else (
  echo Launcher finished. An existing FBCollector server may still be running.
)
echo This window will stay open until you press a key.
pause
exit /b %FBCOLLECTOR_EXIT_CODE%
