@echo off
rem Builds "dist\Y2 Downloader\Y2 Downloader.exe", a zip of it, and (if Inno Setup 6 is
rem installed) an installer "dist\Y2-Downloader-Setup.exe". Run on Windows 10/11.
setlocal
cd /d "%~dp0\.."

rem PYTHON may name the interpreter to use; otherwise the py launcher or python on PATH.
if not exist .venv (
  if defined PYTHON (
    "%PYTHON%" -m venv .venv || goto :fail
  ) else (
    py -3 -m venv .venv 2>nul || python -m venv .venv || goto :fail
  )
)
.venv\Scripts\python -m pip install --quiet --upgrade pip || goto :fail
.venv\Scripts\python -m pip install --quiet --upgrade -r requirements-build.txt || goto :fail

.venv\Scripts\pyinstaller --noconfirm --clean y2downloader.spec || goto :fail

powershell -NoProfile -Command "Compress-Archive -Path 'dist\Y2 Downloader' -DestinationPath 'dist\Y2-Downloader-windows.zip' -Force" || goto :fail

set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if exist "%ISCC%" (
  "%ISCC%" /Q scripts\installer.iss || goto :fail
) else (
  echo Inno Setup 6 not found: skipping the installer. The zip works on its own.
)

echo.
echo Built: dist\Y2 Downloader\Y2 Downloader.exe
echo        dist\Y2-Downloader-windows.zip
exit /b 0

:fail
echo Build failed.
exit /b 1
