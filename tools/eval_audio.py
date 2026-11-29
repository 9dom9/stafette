"""Wie gut versteht die lokale Spracherkennung die Diktate?

1. Die zehn Diktate aus tools/probe/diktate.json vorlesen und aufnehmen (Handy oder PC),
   Dateien benennen wie die ID: D01.m4a, D02.m4a … (mp3, wav, webm, ogg gehen auch).
2. Alle Dateien in einen Ordner legen, dann:

    python tools/eval_audio.py <Ordner>
    python tools/eval_audio.py <Ordner> --whisper medium      # größeres Modell vergleichen

Gemessen wird je Diktat: Wortfehlerrate, ob jedes Medikament und jede Zahl richtig ankam,
Dauer der Umwandlung. Füllwörter („ähm“) zählen nicht. Ergebnis zusätzlich als CSV im Ordner.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.config import settings  # noqa: E402
from app.services import stt  # noqa: E402

DRUGS = ("Metformin", "Ramipril", "Pantoprazol", "Novaminsulfon", "Levodopa")
FILLERS = {"ähm", "äh", "hm", "also", "genau", "so", "ja"}
NUMBER_WORDS = {"null": "0", "eins": "1", "zwei": "2", "drei": "3", "vier": "4", "fünf": "5", "sechs": "6",
                "sieben": "7", "acht": "8", "neun": "9", "zehn": "10", "elf": "11", "zwölf": "12"}


def words(text: str) -> list[str]:
    out = []
    for token in re.findall(r"[a-zäöüß]+|\d+(?:[.,/]\d+)*", text.lower()):
        token = NUMBER_WORDS.get(token, token).replace(",", ".")
        if token not in FILLERS:
            out.append(token)
    return out


def wer(reference: list[str], hypothesis: list[str]) -> float:
    """Wortfehlerrate: Ersetzungen + Auslassungen + Einfügungen, geteilt durch die Wortzahl."""
    prev = list(range(len(hypothesis) + 1))
    for i, ref in enumerate(reference, 1):
        cur = [i] + [0] * len(hypothesis)
        for j, hyp in enumerate(hypothesis, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ref != hyp))
        prev = cur
    return prev[-1] / max(1, len(reference))


def critical(text: str) -> list[str]:
    """Was in der Pflege nicht falsch ankommen darf: Medikamentennamen und Zahlen."""
    found = [d.lower() for d in DRUGS if d.lower() in text.lower()]
    found += [w for w in words(text) if w[0].isdigit()]
    return found


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("ordner")
    parser.add_argument("--whisper", default=None, help="Whisper-Modell, z. B. small oder medium")
    args = parser.parse_args()
    if args.whisper:
        settings.whisper_model = args.whisper
    if not stt.installed():
        sys.exit("faster-whisper fehlt: pip install -r backend/requirements-stt.txt")

    folder = Path(args.ordner)
    diktate = json.loads((ROOT / "tools" / "probe" / "diktate.json").read_text(encoding="utf-8"))
    rows = []
    print(f"Whisper-Modell: {settings.whisper_model} auf {settings.whisper_device}\n")
    for d in diktate:
        audio = next((p for p in sorted(folder.glob(f"{d['id']}.*")) if p.suffix.lower() != ".txt"), None)
        if audio is None:
            print(f"{d['id']}: keine Aufnahme gefunden, übersprungen")
            continue
        started = time.time()
        text, duration = stt.transcribe(str(audio))
        seconds = time.time() - started
        (folder / f"{d['id']}.transkript.txt").write_text(text + "\n", encoding="utf-8")
        ref_words, hyp_words = words(d["text"]), words(text)
        want = critical(d["text"])
        have = critical(text)
        missing = []
        pool = list(have)
        for item in want:
            if item in pool:
                pool.remove(item)
            else:
                missing.append(item)
        rate = wer(ref_words, hyp_words)
        rows.append({"id": d["id"], "audio_s": round(duration), "umwandlung_s": round(seconds, 1),
                     "wortfehler_%": round(100 * rate, 1), "kritisch_gesamt": len(want),
                     "kritisch_falsch": len(missing), "falsch": " ".join(missing)})
        print(f"{d['id']}: {duration:.0f} s Audio in {seconds:.1f} s, Wortfehler {rate:.0%}, "
              f"Medikamente/Zahlen falsch: {len(missing)} von {len(want)} {missing if missing else ''}")
    if not rows:
        sys.exit("Keine Aufnahmen gefunden. Dateien wie D01.m4a benennen.")
    with (folder / f"ergebnis_whisper_{settings.whisper_model}.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), delimiter=";")
        writer.writeheader()
        writer.writerows(rows)
    total_crit = sum(r["kritisch_gesamt"] for r in rows)
    wrong_crit = sum(r["kritisch_falsch"] for r in rows)
    avg_wer = sum(r["wortfehler_%"] for r in rows) / len(rows)
    speed = sum(r["umwandlung_s"] for r in rows) / max(1, sum(r["audio_s"] for r in rows))
    print(f"\nGesamt: Wortfehler im Mittel {avg_wer:.1f} %, Medikamente/Zahlen falsch {wrong_crit} von {total_crit}, "
          f"Umwandlung {speed:.2f} s je Sekunde Audio.")
    print("Die Transkripte liegen als Dxx.transkript.txt im Ordner – bitte lesen, nicht nur zählen.")


if __name__ == "__main__":
    main()
