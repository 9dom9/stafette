"""Stafette starten:  python run.py

Startet Backend und Oberfläche in einem Prozess auf http://localhost:8000
und öffnet den Browser. Einstellungen über Umgebungsvariablen (siehe README).
"""
from __future__ import annotations

import os
import sys
import threading
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "backend"))


def main() -> None:
    try:
        import uvicorn
    except ImportError:
        sys.exit("Es fehlen Pakete. Bitte zuerst:  pip install -r backend/requirements.txt")

    host = os.getenv("STAFETTE_HOST", "127.0.0.1")
    port = int(os.getenv("STAFETTE_PORT", "8000"))
    if not (ROOT / "frontend" / "dist" / "index.html").is_file():
        print("Hinweis: frontend/dist fehlt. Bitte einmal bauen:  cd frontend && npm install && npm run build")
    if os.getenv("STAFETTE_NO_BROWSER", "") != "1":
        threading.Timer(1.5, lambda: webbrowser.open(f"http://localhost:{port}")).start()
    print(f"Stafette läuft auf http://localhost:{port}  (Beenden mit Strg+C)")
    uvicorn.run("app.main:app", host=host, port=port, log_level="warning")


if __name__ == "__main__":
    main()
