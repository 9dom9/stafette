@echo off
setlocal
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo Python wurde nicht gefunden. Bitte Python 3.11 oder neuer von python.org installieren und erneut starten.
  pause
  exit /b 1
)
if not exist .venv (
  echo [1/3] Python-Umgebung wird angelegt ...
  python -m venv .venv
  if errorlevel 1 ( pause & exit /b 1 )
)
echo [2/3] Pakete werden installiert ...
.venv\Scripts\python -m pip install --quiet --disable-pip-version-check -r backend\requirements.txt
if errorlevel 1 ( pause & exit /b 1 )
if not exist .venv\stt-versucht (
  echo       Lokale Spracherkennung: optional, nur beim ersten Mal, kann einige Minuten dauern ...
  .venv\Scripts\python -m pip install --quiet --disable-pip-version-check -r backend\requirements-stt.txt
  echo erledigt> .venv\stt-versucht
)
echo [3/3] Stafette startet auf http://localhost:8000 ...
.venv\Scripts\python run.py
pause
