@echo off
cd /d "%~dp0"
py -m gallery_dl --version >nul 2>&1
if errorlevel 1 (
  echo Installation de gallery-dl, patiente un instant...
  py -m pip install -U gallery-dl
)
where pyw >nul 2>&1
if errorlevel 1 (
  py "%~dp0patreon_downloader.py"
) else (
  start "" pyw "%~dp0patreon_downloader.py"
)
