"""Vorrat und Reichweite – reine Arithmetik, keine klinische Bewertung."""
from __future__ import annotations

import datetime as dt
import math
from typing import Any

DOSE_KEYS = ("dose_morning", "dose_noon", "dose_evening", "dose_night")

# Solange eine Anforderung in einem dieser Zustände ist, gilt der Bedarf als „unterwegs“.
OPEN_RX_STATES = ("draft", "requested", "issued", "at_pharmacy", "in_progress", "ready", "delivered")


def fmt_num(value: float | None) -> str:
    if value is None:
        return ""
    return f"{value:g}".replace(".", ",")


def daily_dose(med: dict[str, Any]) -> float:
    if med.get("prn"):
        return 0.0
    return float(sum(med.get(k) or 0 for k in DOSE_KEYS))


def dose_text(med: dict[str, Any]) -> str:
    if med.get("prn"):
        note = (med.get("prn_note") or "").strip()
        return f"bei Bedarf: {note}" if note else "bei Bedarf"
    return "-".join(fmt_num(med.get(k) or 0) for k in DOSE_KEYS)


def remaining(med: dict[str, Any], today: dt.date) -> float | None:
    """Rechnerischer Bestand heute: gezählter Bestand minus Verbrauch seit der Zählung."""
    stock = med.get("stock")
    if stock is None:
        return None
    days = 0
    if med.get("stock_date"):
        try:
            days = max(0, (today - dt.date.fromisoformat(med["stock_date"])).days)
        except ValueError:
            days = 0
    return max(0.0, float(stock) - daily_dose(med) * days)


def days_left(med: dict[str, Any], today: dt.date) -> int | None:
    rest = remaining(med, today)
    per_day = daily_dose(med)
    if rest is None or per_day <= 0:
        return None
    return int(math.floor(rest / per_day + 1e-9))


def level(med: dict[str, Any], today: dt.date, threshold: int) -> str:
    if med.get("prn"):
        return "prn"
    left = days_left(med, today)
    if left is None:
        return "unknown"
    if left <= 3:
        return "critical"
    if left <= threshold:
        return "low"
    return "ok"


def view(med: dict[str, Any], today: dt.date, threshold: int, open_ids: set[str]) -> dict[str, Any]:
    out = dict(med)
    left = days_left(med, today)
    rest = remaining(med, today)
    out["daily"] = daily_dose(med)
    out["dosage"] = dose_text(med)
    out["remaining"] = None if rest is None else round(rest, 2)
    out["days_left"] = left
    out["runs_out_on"] = (today + dt.timedelta(days=left)).isoformat() if left is not None else None
    out["level"] = level(med, today, threshold)
    out["open_request"] = med["id"] in open_ids
    return out
