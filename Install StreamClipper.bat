@echo off
cd /d "%~dp0"
echo Setting up StreamClipper...
python -m pip install -r requirements.txt
if errorlevel 1 goto fail
echo.
echo Installing auto captions (optional)...
python -m pip install -r requirements-captions.txt
if errorlevel 1 echo Captions could not be installed - StreamClipper still works without them.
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
