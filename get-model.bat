@echo off
rem Double-click for the default model, or: get-model.bat lowram  /  get-model.bat bigbox
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0get-model.ps1" %*
pause
