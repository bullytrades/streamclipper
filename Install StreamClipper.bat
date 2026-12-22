@echo off
cd /d "%~dp0"
echo Setting up StreamClipper...
rem Auto captions need Python 3.12 (brand-new Pythons are not supported by them yet).
rem If the Python launcher "py" is here, use 3.12 - and install it if it's missing.
set "PY=python"
where py >nul 2>nul
if errorlevel 1 goto install
py -V:3.12 -c "pass" >nul 2>nul
if not errorlevel 1 goto use312
echo Getting Python 3.12 (needed for auto captions)...
py install 3.12
py -V:3.12 -c "pass" >nul 2>nul
if errorlevel 1 goto install
:use312
set "PY=py -V:3.12"
echo Using Python 3.12.
:install
%PY% -m pip install -r requirements.txt
if errorlevel 1 goto fail
echo.
echo Installing auto captions (optional)...
%PY% -m pip install -r requirements-captions.txt
if errorlevel 1 echo Captions could not be installed - StreamClipper still works without them.
%PY% -m clipper shortcut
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
