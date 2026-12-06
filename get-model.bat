@echo off
rem Double-click to download the default model into models\ (about 4.7 GB).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0get-model.ps1"
pause
