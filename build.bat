@echo off
REM Buduje program i instalator InkReset na Windows.
REM Wymaga: Python 3.10-3.13 (python.org, zaznacz "Add to PATH")
REM         Inno Setup 6 (jrsoftware.org/isinfo.php) - do zbudowania instalatora
setlocal
cd /d "%~dp0"

if not exist .venv (python -m venv .venv || goto :err)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip >nul
pip install -r requirements.txt || goto :err

echo.
echo === 1/2  Budowanie programu (dist\InkReset\) ===
pyinstaller --noconfirm --clean InkReset.spec || goto :err

echo.
echo === 2/2  Budowanie instalatora ===
set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" set "ISCC=%LocalAppData%\Programs\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" (
  echo Nie znaleziono Inno Setup 6 - zainstaluj go z https://jrsoftware.org/isdl.php
  echo i uruchom build.bat ponownie. Program bez instalatora jest w dist\InkReset\
  pause
  exit /b 1
)
"%ISCC%" installer\InkReset.iss || goto :err

echo.
echo Gotowe:  dist\InkReset-Setup-2.0.0.exe
pause
exit /b 0
:err
echo.
echo Blad budowania - sprawdz komunikaty powyzej.
pause
exit /b 1
