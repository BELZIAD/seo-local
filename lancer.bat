@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv\installe.ok (
  echo Installation des composants (une seule fois)...
  python -m venv .venv || (echo Python introuvable : installez-le depuis python.org en cochant "Add Python to PATH" & pause & exit /b 1)
  call .venv\Scripts\activate
  python -m pip install --upgrade pip
  pip install -r requirements.txt || (echo Echec de l'installation. Verifiez votre connexion Internet. & pause & exit /b 1)
  echo ok> .venv\installe.ok
) else (
  call .venv\Scripts\activate
)
start "" http://127.0.0.1:5000
python app.py
pause
