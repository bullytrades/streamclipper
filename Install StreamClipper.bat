@echo off
cd /d "%~dp0"
echo Setting up StreamClipper...
python -m pip install -r requirements.txt
if errorlevel 1 goto fail
python -m clipper shortcut
if errorlevel 1 goto fail
echo.
echo Done! Double-click the StreamClipper icon on your desktop.
pause
exit /b 0
:fail
echo.
echo Something went wrong - take a screenshot of this window.
pause
exit /b 1
