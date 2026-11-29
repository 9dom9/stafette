"""Wie gut sortiert die Zuordnung? Vergleicht Regeln und lokales Sprachmodell mit einem Testkorpus.

Aufruf (im Projektordner, Ollama sollte laufen):

    python tools/eval_sis.py                              # nimmt tools/probe/korpus_10.json
    python tools/eval_sis.py tools/testkorpus.json
    python tools/eval_sis.py --model qwen2.5:14b          # anderes Modell ausprobieren

Format des Korpus: Liste von Notizen, jede mit ``saetze`` = [{"text": ..., "feld": ..., "auch_ok": [...]}].
Erlaubte Felder: b, tf1 … tf6, x (nicht verwenden). ``auch_ok`` ist optional: Felder, die eine
Pflegefachkraft ebenfalls vertreten würde. Gezählt wird streng (nur ``feld``) und tolerant (auch ``auch_ok``).
Nur erfundene Texte verwenden – niemals echte Dokumentation.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.config import settings  # noqa: E402
from app.services import llm, sis_logic  # noqa: E402

VALID = {"b", "tf1", "tf2", "tf3", "tf4", "tf5", "tf6", "x"}


def report(name: str, rows: list[tuple[str, str, list[str], str]], seconds: float | None = None) -> None:
    strict = sum(1 for _, want, _, got in rows if got == want)
    lenient = sum(1 for _, want, alt, got in rows if got == want or got in alt)
    total = len(rows)
    timing = f", {seconds:.0f} s" if seconds is not None else ""
    print(f"\n{name}: streng {strict}/{total} ({strict / total:.0%}), tolerant {lenient}/{total} ({lenient / total:.0%}){timing}")
    # Das gefährlichste Fehlerbild: ein Inhaltssatz landet bei „nicht verwenden“ und fehlt in der SIS.
    lost = [(t, w) for t, w, alt, g in rows if g == "x" and w != "x" and "x" not in alt]
    print(f"  Inhalt als „nicht verwenden“ verworfen: {len(lost)}")
    confusion = Counter((want, got) for _, want, alt, got in rows if got != want and got not in alt)
    for (want, got), count in confusion.most_common():
        print(f"  {count} × erwartet {want}, bekommen {got}")
    for text, want, alt, got in rows:
        if got != want and got not in alt:
            print(f"    [{want} → {got}] {text[:110]}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("korpus", nargs="?", default=str(ROOT / "tools" / "probe" / "korpus_10.json"))
    parser.add_argument("--model", default=None, help="anderes Ollama-Modell, z. B. qwen2.5:14b")
    args = parser.parse_args()
    if args.model:
        settings.llm_model = args.model

    path = Path(args.korpus)
    notes = json.loads(path.read_text(encoding="utf-8"))
    rules: list[tuple[str, str, list[str], str]] = []
    model: list[tuple[str, str, list[str], str]] = []
    status = llm.status()
    use_model = status["reachable"] and status["model_available"]
    if not use_model:
        print(f"Hinweis: Sprachmodell {settings.llm_model} unter {settings.ollama_url} nicht erreichbar – nur Regeln.")
    started = time.time()
    for note in notes:
        sentences = [s["text"] for s in note["saetze"]]
        wanted = [(s["feld"], s.get("auch_ok", [])) for s in note["saetze"]]
        bad = {w for w, alt in wanted for f in [w, *alt] if f not in VALID}
        if bad:
            sys.exit(f"Unbekanntes Feld in Notiz {note.get('id')}: {bad}")
        for text, (want, alt) in zip(sentences, wanted):
            rules.append((text, want, alt, sis_logic.classify_rule(text)))
        if use_model:
            labels, engine, hint = sis_logic.classify(sentences)
            if engine != "llm":
                print(f"Notiz {note.get('id')}: {hint}")
                use_model = False
                continue
            for text, (want, alt), label in zip(sentences, wanted, labels):
                model.append((text, want, alt, label["field"]))
    print(f"Korpus: {path.name}, {len(notes)} Notizen, {len(rules)} Sätze")
    report("Regeln (Stichwörter)", rules)
    if model:
        report(f"Sprachmodell {settings.llm_model}", model, time.time() - started)


if __name__ == "__main__":
    main()
