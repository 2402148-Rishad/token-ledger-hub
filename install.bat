@echo off
powershell -ExecutionPolicy Bypass -File "%~dp0install.ps1"
if "%1" neq "--silent" pause
