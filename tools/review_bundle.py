"""Fasst die sicherheitsrelevanten Quelltexte in EINER Textdatei zusammen – für eine Durchsicht durch Dritte.

    python tools/review_bundle.py        → schreibt review-bundle.txt in den Projektordner

Hintergrund: Manche KI-Assistenten können ZIP-Archive nicht lesen. Eine einzelne Textdatei
mit Zeilennummern können sie lesen und zitieren.
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = [
    "README.md",
    "backend/app/db.py",
    "backend/app/security.py",
    "backend/app/access.py",
    "backend/app/messages.py",
    "backend/app/audit.py",
    "backend/app/routers/core.py",
    "backend/app/routers/residents.py",
    "backend/app/routers/sis.py",
    "backend/app/routers/rx.py",
    "backend/app/routers/appointments.py",
    "backend/app/routers/dashboard.py",
    "backend/app/services/sis_logic.py",
    "backend/app/services/llm.py",
    "backend/tests/test_hardening.py",
]


def main() -> None:
    parts = ["Stafette – Quelltexte zur Durchsicht. Jede Datei beginnt mit einer Kopfzeile, die Zeilen sind nummeriert.\n"]
    for name in FILES:
        lines = (ROOT / name).read_text(encoding="utf-8").splitlines()
        parts.append(f"\n\n===== DATEI: {name} ({len(lines)} Zeilen) =====\n")
        parts.extend(f"{number:4d}| {line}\n" for number, line in enumerate(lines, 1))
    target = ROOT / "review-bundle.txt"
    target.write_text("".join(parts), encoding="utf-8")
    print(f"{target.name}: {len(FILES)} Dateien, {target.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
