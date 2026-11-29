"""Anbindung an ein lokales Sprachmodell über Ollama.

Die Plattform funktioniert auch ohne Sprachmodell: Dann greift die
regelbasierte Vorsortierung, und die Formulierungshilfe ist abgeschaltet.
"""
from __future__ import annotations

import json
from typing import Any

import httpx

from ..config import settings


class LLMUnavailable(Exception):
    """Ollama läuft nicht, das Modell fehlt oder die Antwort ist unbrauchbar."""


def status() -> dict[str, Any]:
    info: dict[str, Any] = {
        "url": settings.ollama_url, "model": settings.llm_model,
        "reachable": False, "model_available": False, "models": [],
    }
    try:
        resp = httpx.get(f"{settings.ollama_url}/api/tags", timeout=2.5)
        resp.raise_for_status()
        names = [m.get("name", "") for m in resp.json().get("models", [])]
    except (httpx.HTTPError, ValueError):
        return info
    info["reachable"] = True
    info["models"] = names
    wanted = settings.llm_model
    info["model_available"] = any(n == wanted or n.split(":")[0] == wanted for n in names)
    return info


def chat(system: str, user: str, schema: dict[str, Any] | None = None) -> str:
    payload: dict[str, Any] = {
        "model": settings.llm_model,
        "stream": False,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        # Temperatur 0: gleiche Eingabe, gleiche Ausgabe – wichtig für die Nachvollziehbarkeit.
        "options": {"temperature": 0, "num_ctx": 8192},
    }
    if schema is not None:
        payload["format"] = schema
    try:
        resp = httpx.post(f"{settings.ollama_url}/api/chat", json=payload, timeout=settings.llm_timeout)
    except httpx.HTTPError as exc:
        raise LLMUnavailable(
            f"Das lokale Sprachmodell ist nicht erreichbar ({settings.ollama_url}). Läuft Ollama?"
        ) from exc
    if resp.status_code == 404:
        raise LLMUnavailable(
            f"Das Modell „{settings.llm_model}“ ist in Ollama nicht vorhanden "
            f"(ollama pull {settings.llm_model})."
        )
    if resp.status_code != 200:
        raise LLMUnavailable(f"Ollama meldet einen Fehler ({resp.status_code}).")
    try:
        content = resp.json()["message"]["content"]
    except (ValueError, KeyError, TypeError) as exc:
        raise LLMUnavailable("Ollama hat eine unerwartete Antwort geliefert.") from exc
    if not isinstance(content, str):
        raise LLMUnavailable("Ollama hat eine unerwartete Antwort geliefert.")
    return content


def chat_json(system: str, user: str, schema: dict[str, Any]) -> dict[str, Any]:
    content = chat(system, user, schema)
    try:
        data = json.loads(content)
    except ValueError as exc:
        raise LLMUnavailable("Das Sprachmodell hat kein gültiges JSON geliefert.") from exc
    if not isinstance(data, dict):
        raise LLMUnavailable("Das Sprachmodell hat kein JSON-Objekt geliefert.")
    return data
