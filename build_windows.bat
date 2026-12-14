@echo off
REM Build a portable POOF! folder (dist\POOF\POOF.exe) on Windows.
python -m venv .venv || goto :error
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements-dev.txt || goto :error
python -m pytest -q || goto :error
pyinstaller --noconfirm poof.spec || goto :error
echo.
echo Built dist\POOF\POOF.exe  -- remember: OBS Studio 28+ must be installed for the virtual camera.
goto :eof
:error
echo Build failed with error %errorlevel%.
exit /b %errorlevel%
