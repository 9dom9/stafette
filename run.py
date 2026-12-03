"""Stafette starten:  python run.py

Startet Backend und Oberfläche in einem Prozess auf http://localhost:8000
und öffnet den Browser. Einstellungen über Umgebungsvariablen (siehe README).
"""
from __future__ import annotations

import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "backend"))


def open_when_ready(port: int, timeout: float = 120.0) -> None:
    """Browser erst öffnen, wenn der Server wirklich antwortet (Windows braucht beim ersten Start oft länger)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                break
        except OSError:
            time.sleep(0.3)
    else:
        print(f"Der Server antwortet noch nicht. Bitte http://localhost:{port} gleich selbst im Browser öffnen.")
        return
    webbrowser.open(f"http://localhost:{port}")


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
        threading.Thread(target=open_when_ready, args=(port,), daemon=True).start()
    print(f"Stafette läuft auf http://localhost:{port}  (Beenden mit Strg+C)")
    uvicorn.run("app.main:app", host=host, port=port, log_level="warning")


if __name__ == "__main__":
    main()
