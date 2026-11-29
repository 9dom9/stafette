"""Lokale Spracherkennung mit faster-whisper.

Die Aufnahme wird auf diesem Rechner in Text umgewandelt und danach sofort
gelöscht. Gespeichert wird nur der Text, den die Pflegekraft geprüft hat.
"""
from __future__ import annotations

import importlib.util
import threading
from typing import Any

from ..config import settings


class STTUnavailable(Exception):
    pass


# Fachwörter als Starthilfe für die Erkennung (kein Inhalt, nur Vokabular).
VOCABULARY = (
    "Pflegedokumentation, Strukturierte Informationssammlung, SIS, Bewohnerin, Bewohner, "
    "Rollator, Rollstuhl, Transfer, Dekubitus, Inkontinenz, Kompressionsstrümpfe, Hörgerät, "
    "Blutzucker, Insulin, Marcumar, Metformin, Ramipril, Pantoprazol, Novaminsulfon, "
    "Wohnbereich, Angehörige, Betreuerin, Hausarzt, Pflegegrad."
)

_model: Any = None
_lock = threading.Lock()
_last_error = ""


def installed() -> bool:
    return importlib.util.find_spec("faster_whisper") is not None


def status() -> dict[str, Any]:
    return {
        "available": installed(),
        "engine": "faster-whisper",
        "model": settings.whisper_model,
        "loaded": _model is not None,
        "error": _last_error,
    }


def transcribe(path: str) -> tuple[str, float]:
    """Gibt (Text, Dauer in Sekunden) zurück."""
    global _model, _last_error
    if not installed():
        raise STTUnavailable(
            "Die lokale Spracherkennung ist nicht installiert "
            "(pip install -r backend/requirements-stt.txt). Text lässt sich weiterhin eintippen oder einfügen."
        )
    with _lock:
        try:
            if _model is None:
                from faster_whisper import WhisperModel  # type: ignore

                _model = WhisperModel(
                    settings.whisper_model,
                    device=settings.whisper_device,
                    compute_type=settings.whisper_compute,
                )
            segments, info = _model.transcribe(
                path,
                language="de",
                beam_size=5,
                vad_filter=True,
                condition_on_previous_text=False,
                initial_prompt=VOCABULARY,
            )
            text = " ".join(seg.text.strip() for seg in segments).strip()
            _last_error = ""
            return text, float(getattr(info, "duration", 0.0) or 0.0)
        except STTUnavailable:
            raise
        except Exception as exc:  # Modell-Download, kaputte Datei, fehlender Codec …
            _last_error = str(exc)[:300]
            raise STTUnavailable(
                "Die Aufnahme konnte nicht in Text umgewandelt werden. "
                "Beim ersten Start lädt die Spracherkennung ihr Modell aus dem Internet – "
                f"danach arbeitet sie ohne Verbindung. Technischer Hinweis: {_last_error}"
            ) from exc
