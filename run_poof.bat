@echo off
REM Double-click launcher for a source checkout (after following the README setup).
if exist .venv\Scripts\pythonw.exe (
  start "" .venv\Scripts\pythonw.exe -m poof %*
) else (
  start "" pythonw -m poof %*
)
