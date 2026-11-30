@echo off
REM Buduje wersje przenosna: jeden plik dist\InkReset.exe (bez instalacji).
setlocal
cd /d "%~dp0"
if not exist .venv (python -m venv .venv || goto :err)
call .venv\Scripts\activate.bat
pip install -r requirements.txt || goto :err
set INKRESET_ONEFILE=1
pyinstaller --noconfirm --clean InkReset.spec || goto :err
echo.
echo Gotowe:  dist\InkReset.exe
pause
exit /b 0
:err
echo Blad budowania.
pause
exit /b 1
