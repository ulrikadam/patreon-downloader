@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ==============================================
echo   Creation de "Patreon Downloader.exe"
echo   (a faire une seule fois, ~2 minutes)
echo ==============================================
echo.
py -m pip install -U pyinstaller gallery-dl
if errorlevel 1 goto erreur
echo.
echo Compilation en cours...
py -m PyInstaller --noconfirm --clean --onefile --windowed --name "Patreon Downloader" --collect-all gallery_dl --collect-all certifi patreon_downloader.py
if errorlevel 1 goto erreur
copy /Y "dist\Patreon Downloader.exe" "Patreon Downloader.exe" >nul
rmdir /S /Q build 2>nul
rmdir /S /Q dist 2>nul
del /Q "Patreon Downloader.spec" 2>nul
echo.
echo TERMINE : "Patreon Downloader.exe" est dans ce dossier.
echo Tu peux le deplacer ou le copier ou tu veux.
pause
exit /b 0
:erreur
echo.
echo ERREUR : la creation a echoue. Copie le message ci-dessus et envoie-le moi.
pause
exit /b 1
