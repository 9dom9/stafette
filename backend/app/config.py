"""Zentrale Konfiguration.

Jeder Wert lässt sich über eine Umgebungsvariable mit dem Präfix ``STAFETTE_``
überschreiben. Ohne Variablen startet die App lokal im Demo-Modus.
"""
from __future__ import annotations

import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BACKEND_DIR.parent


def _flag(name: str, default: str) -> bool:
    return os.getenv(name, default).strip().lower() in ("1", "true", "yes", "on", "ja")


class Settings:
    def __init__(self) -> None:
        self.reload()

    def reload(self) -> None:
        self.data_dir = Path(os.getenv("STAFETTE_DATA_DIR", str(ROOT_DIR / "data")))
        self.db_path = Path(os.getenv("STAFETTE_DB_PATH", str(self.data_dir / "stafette.db")))
        self.static_dir = Path(os.getenv("STAFETTE_STATIC_DIR", str(ROOT_DIR / "frontend" / "dist")))

        # Demo-Modus: legt beim ersten Start erfundene Organisationen, Konten und
        # Bewohner*innen an und zeigt die Demo-Zugänge auf der Anmeldeseite.
        self.demo = _flag("STAFETTE_DEMO", "1")
        self.demo_password = os.getenv("STAFETTE_DEMO_PASSWORD", "Pflege-Demo-2026")
        self.allow_registration = _flag("STAFETTE_ALLOW_REGISTRATION", "1")
        self.session_hours = float(os.getenv("STAFETTE_SESSION_HOURS", "10"))

        # Lokales Sprachmodell (Ollama). Es verlassen keine Daten den Rechner.
        self.ollama_url = os.getenv("STAFETTE_OLLAMA_URL", "http://localhost:11434").rstrip("/")
        self.llm_model = os.getenv("STAFETTE_LLM_MODEL", "qwen2.5:7b")
        self.llm_timeout = float(os.getenv("STAFETTE_LLM_TIMEOUT", "120"))

        # Lokale Spracherkennung (faster-whisper).
        self.whisper_model = os.getenv("STAFETTE_WHISPER_MODEL", "small")
        self.whisper_device = os.getenv("STAFETTE_WHISPER_DEVICE", "cpu")
        self.whisper_compute = os.getenv("STAFETTE_WHISPER_COMPUTE", "int8")
        self.max_audio_mb = int(os.getenv("STAFETTE_MAX_AUDIO_MB", "25"))

        # Anhänge an Rückfragen (PDF, PNG, JPG).
        self.max_attachment_mb = int(os.getenv("STAFETTE_MAX_ATTACHMENT_MB", "10"))

        # Browser-Diktat schickt Audio an den Browser-Hersteller. Standard: aus.
        self.allow_browser_stt = _flag("STAFETTE_ALLOW_BROWSER_STT", "0")

        # Ab wie vielen Tagen Reichweite ein Medikament als „knapp“ gilt.
        self.low_stock_days = int(os.getenv("STAFETTE_LOW_STOCK_DAYS", "7"))


settings = Settings()
