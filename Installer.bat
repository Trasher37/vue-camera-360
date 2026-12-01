@echo off
cd /d "%~dp0"
echo === Installation de Vue camera 360 ===
where python >nul 2>nul
if errorlevel 1 goto nopython

python -m pip install --upgrade pip
python -m pip install -r requirements.txt
if errorlevel 1 goto echec
rem sans dependances : evite pyfrpc (compilation C++) et ne touche pas a PyTorch
python -m pip install --no-deps streetlevel pyequilib
if errorlevel 1 goto echec

rem PyTorch : on garde l'installation existante (eventuellement GPU/CUDA)
python -c "import torch, torchvision" >nul 2>nul
if not errorlevel 1 goto torchok
python -c "import torch" >nul 2>nul
if not errorlevel 1 goto torchsansvision

echo PyTorch absent : installation de la version CPU...
python -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
if errorlevel 1 goto echec
goto fin

:torchok
echo PyTorch et torchvision deja installes : on les garde.
goto fin

:torchsansvision
echo.
echo PyTorch est installe mais pas torchvision.
echo Pour ne pas casser votre PyTorch, installez la version de torchvision
echo qui lui correspond (voir https://pytorch.org/get-started/previous-versions/).
python -c "import torch; print('Votre PyTorch :', torch.__version__)"
pause
exit /b 1

:nopython
echo.
echo Python n'est pas installe (ou pas dans le PATH).
echo Installez-le depuis https://www.python.org/downloads/ en cochant "Add python.exe to PATH",
echo puis relancez ce fichier.
pause
exit /b 1

:echec
echo.
echo L'installation a echoue, voir les messages ci-dessus.
pause
exit /b 1

:fin
echo.
echo Creation des raccourcis "Vue camera 360" (menu Demarrer et Bureau)...
python creer_raccourcis.py
echo.
echo Installation terminee. Ouvrez "Vue camera 360" depuis le menu Demarrer ou le Bureau.
echo (Ou "Lancer vue camera.bat" pour la version avec fenetre de serveur.)
pause
