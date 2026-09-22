@echo off
cd /d "%~dp0"
echo === Installation de Vue camera 360 ===
where python >nul 2>nul
if errorlevel 1 (
  echo.
  echo Python n'est pas installe.
  echo Installez-le depuis https://www.python.org/downloads/ en cochant "Add python.exe to PATH",
  echo puis relancez ce fichier.
  pause
  exit /b 1
)
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
if errorlevel 1 (
  echo.
  echo L'installation a echoue, voir les messages ci-dessus.
  pause
  exit /b 1
)
echo.
echo Installation terminee. Lancez "Lancer vue camera.bat".
pause
