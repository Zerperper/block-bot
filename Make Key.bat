@echo off
rem Make a Block Bot key. Only works on this PC (it has the private signing key in license\).
cd /d "%~dp0"
set "PY=%LOCALAPPDATA%\spacebot\venv\Scripts\python.exe"
set /p MID=Paste the PC ID from the loader (or type any for every PC): 
set /p DAYS=Days until it expires (0 = never): 
set /p NAME=Name for this key (optional): 
echo.
"%PY%" keygen.py %MID% %DAYS% %NAME%
echo.
echo Copy the BB1-... line above into the loader on that PC. (Also saved in license\issued.txt)
pause
