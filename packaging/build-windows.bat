@echo off
rem Build the Windows onedir and stage a release zip (top folder: QBot\).
rem   packaging\build-windows.bat [OUTDIR]     (default: release\)
rem Needs 64-bit Python 3.11+ with:
rem   pip install pyinstaller==6.22.3 numpy==1.26.4 llama-cpp-python==0.3.34 --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu
setlocal
set ROOT=%~dp0..
set OUT=%~1
if "%OUT%"=="" set OUT=%ROOT%\release
if "%PYTHON%"=="" set PYTHON=python
cd /d "%ROOT%" || exit /b 1
for /f %%v in ('%PYTHON% -c "import qbot; print(qbot.__version__)"') do set VERSION=%%v
%PYTHON% -m PyInstaller --noconfirm --clean --distpath dist --workpath build packaging\qbot.spec || exit /b 1
%PYTHON% packaging\stage.py dist\QBot "%OUT%" QBot-%VERSION%-windows-x86_64 --zip || exit /b 1
