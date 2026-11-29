"""Sprachnotizen und SIS-Entwurf.

Ablauf: Aufnahme → Text (lokal) → Text prüfen → Sätze zuordnen →
in den Entwurf übernehmen → formulieren, Matrix ausfüllen, prüfen →
Freigabe durch eine Pflegefachkraft.
"""
from __future__ import annotations

import datetime as dt
import os
import tempfile
import time
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from .. import audit
from ..access import facility_resident, user_names
from ..config import settings
from ..db import dumps, loads, many, new_id, now, ro, today, tx
from ..security import PFK_ROLES, Ctx, auth, need_pfk, need_type
from ..services import llm, sis_logic, stt
from ..services.sis_logic import FIELDS, MAX_TRANSCRIPT

router = APIRouter(prefix="/api")

MAX_FIELD_CHARS = 6000


@router.get("/sis/meta")
def sis_meta(ctx: Ctx = Depends(auth)):
    """Feldtitel, Leitfragen und Risiken – eine Quelle für Oberfläche und Prüfungen."""
    need_type(ctx, "facility")
    return {
        "fields": [{"id": f, **sis_logic.FIELD_INFO[f]} for f in FIELDS],
        "matrix_rows": list(sis_logic.MATRIX_ROWS),
        "risks": [{"id": r, "label": sis_logic.RISK_LABELS[r]} for r in sis_logic.RISKS],
    }


# ---------------------------------------------------------- Spracherkennung

@router.post("/stt")
def speech_to_text(file: UploadFile = File(...), ctx: Ctx = Depends(auth)):
    """Wandelt eine Aufnahme lokal in Text um. Die Audiodatei wird danach gelöscht."""
    need_type(ctx, "facility")
    suffix = Path(file.filename or "").suffix.lower()
    if not suffix or len(suffix) > 6 or not suffix[1:].isalnum():
        suffix = ".webm"
    limit = settings.max_audio_mb * 1024 * 1024
    tmp_dir = settings.data_dir / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(delete=False, suffix=suffix, dir=str(tmp_dir))
    started = time.time()
    try:
        size = 0
        while True:
            chunk = file.file.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > limit:
                raise HTTPException(413, f"Die Aufnahme ist größer als {settings.max_audio_mb} MB.")
            handle.write(chunk)
        handle.close()
        if size == 0:
            raise HTTPException(422, "Die Aufnahme ist leer.")
        try:
            text, duration = stt.transcribe(handle.name)
        except stt.STTUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
    finally:
        if not handle.closed:
            handle.close()
        try:
            os.unlink(handle.name)
        except OSError:
            pass
    return {
        "text": text, "duration_s": round(duration, 1), "engine": "faster-whisper",
        "model": settings.whisper_model, "seconds": round(time.time() - started, 1),
    }


# -------------------------------------------------------------- Sprachnotizen

class NoteIn(BaseModel):
    transcript: str = Field(min_length=1, max_length=MAX_TRANSCRIPT)
    source: Literal["recording", "upload", "text", "browser"] = "text"
    duration_s: float | None = Field(None, ge=0, le=7200)
    stt_engine: str = Field("", max_length=40)


class SegmentPatch(BaseModel):
    i: int = Field(ge=0)
    field: Literal["b", "tf1", "tf2", "tf3", "tf4", "tf5", "tf6", "x"]


class NotePatch(BaseModel):
    transcript: str | None = Field(None, min_length=1, max_length=MAX_TRANSCRIPT)
    segments: list[SegmentPatch] | None = None


def _fresh_segments(text: str) -> list[dict[str, Any]]:
    return [{"i": i, "text": s, "field": None, "by": None} for i, s in enumerate(sis_logic.split_sentences(text))]


def _note_out(row: Any) -> dict[str, Any]:
    out = dict(row)
    out["segments"] = loads(out["segments"], [])
    return out


def _note_or_404(c, ctx: Ctx, note_id: str) -> dict[str, Any]:
    need_type(ctx, "facility")
    row = c.execute(
        "SELECT n.*, u.display_name AS author_name FROM voice_notes n JOIN users u ON u.id = n.author_id "
        "WHERE n.id = ? AND n.facility_id = ?", (note_id, ctx.org_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Sprachnotiz nicht gefunden.")
    return _note_out(row)


def _notes_of(c, resident_id: str) -> list[dict[str, Any]]:
    return [_note_out(r) for r in c.execute(
        "SELECT n.*, u.display_name AS author_name FROM voice_notes n JOIN users u ON u.id = n.author_id "
        "WHERE n.resident_id = ? ORDER BY n.created_at DESC, n.rowid DESC", (resident_id,),
    )]


@router.get("/residents/{resident_id}/notes")
def list_notes(resident_id: str, ctx: Ctx = Depends(auth)):
    with ro() as c:
        facility_resident(c, ctx, resident_id)
        return _notes_of(c, resident_id)


@router.post("/residents/{resident_id}/notes")
def create_note(resident_id: str, body: NoteIn, ctx: Ctx = Depends(auth)):
    text = body.transcript.strip()
    segments = _fresh_segments(text)
    if not segments:
        raise HTTPException(422, "Der Text enthält keinen verwertbaren Satz.")
    with tx() as c:
        facility_resident(c, ctx, resident_id)
        nid, ts = new_id(), now()
        c.execute(
            "INSERT INTO voice_notes(id, resident_id, facility_id, author_id, source, duration_s, stt_engine, "
            "transcript, segments, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (nid, resident_id, ctx.org_id, ctx.user_id, body.source, body.duration_s, body.stt_engine,
             text, dumps(segments), ts, ts),
        )
        audit.log(c, ctx, "note.create", "resident", resident_id, f"{len(segments)} Sätze")
        return _note_or_404(c, ctx, nid)


@router.post("/notes/{note_id}/classify")
def classify_note(note_id: str, ctx: Ctx = Depends(auth)):
    """Ordnet die Sätze den SIS-Feldern zu (Sprachmodell, sonst Regeln)."""
    with ro() as c:
        note = _note_or_404(c, ctx, note_id)
    if note["status"] == "used":
        raise HTTPException(409, "Diese Notiz steckt bereits in einem SIS-Entwurf.")
    sentences = [s["text"] for s in note["segments"]]
    # Der Modellaufruf läuft außerhalb der Transaktion – er kann dauern.
    labels, engine, hint = sis_logic.classify(sentences)
    segments = [{"i": i, "text": s, "field": labels[i]["field"], "by": labels[i]["by"]}
                for i, s in enumerate(sentences)]
    with tx() as c:
        current = _note_or_404(c, ctx, note_id)
        if current["status"] == "used" or current["transcript"] != note["transcript"]:
            raise HTTPException(409, "Die Notiz wurde zwischenzeitlich geändert. Bitte erneut zuordnen.")
        c.execute("UPDATE voice_notes SET segments = ?, classifier = ?, status = 'classified', updated_at = ? WHERE id = ?",
                  (dumps(segments), engine, now(), note_id))
        audit.log(c, ctx, "note.classify", "resident", note["resident_id"],
                  "Sprachmodell" if engine == "llm" else "Regeln")
        out = _note_or_404(c, ctx, note_id)
    return {"note": out, "engine": engine, "model": settings.llm_model if engine == "llm" else "", "hint": hint}


@router.patch("/notes/{note_id}")
def update_note(note_id: str, body: NotePatch, ctx: Ctx = Depends(auth)):
    with tx() as c:
        note = _note_or_404(c, ctx, note_id)
        if note["status"] == "used":
            raise HTTPException(409, "Diese Notiz steckt bereits in einem SIS-Entwurf und ist gesperrt.")
        if body.transcript is not None and body.transcript.strip() != note["transcript"]:
            text = body.transcript.strip()
            segments = _fresh_segments(text)
            if not segments:
                raise HTTPException(422, "Der Text enthält keinen verwertbaren Satz.")
            c.execute("UPDATE voice_notes SET transcript = ?, segments = ?, classifier = '', status = 'new', "
                      "updated_at = ? WHERE id = ?", (text, dumps(segments), now(), note_id))
        elif body.segments is not None:
            segments = note["segments"]
            for change in body.segments:
                if change.i >= len(segments):
                    raise HTTPException(422, "Satznummer außerhalb der Notiz.")
                segments[change.i]["field"] = change.field
                segments[change.i]["by"] = "manual"
            status = "classified" if all(s["field"] for s in segments) else note["status"]
            c.execute("UPDATE voice_notes SET segments = ?, status = ?, updated_at = ? WHERE id = ?",
                      (dumps(segments), status, now(), note_id))
        return _note_or_404(c, ctx, note_id)


@router.delete("/notes/{note_id}")
def delete_note(note_id: str, ctx: Ctx = Depends(auth)):
    with tx() as c:
        note = _note_or_404(c, ctx, note_id)
        if note["status"] == "used":
            raise HTTPException(409, "Diese Notiz ist Quelle eines SIS-Entwurfs und kann nicht gelöscht werden.")
        if note["author_id"] != ctx.user_id and ctx.role not in PFK_ROLES:
            raise HTTPException(403, "Nur die Verfasser*in oder eine Pflegefachkraft kann die Notiz löschen.")
        c.execute("DELETE FROM voice_notes WHERE id = ?", (note_id,))
        audit.log(c, ctx, "note.delete", "resident", note["resident_id"])
    return {"ok": True}


# ------------------------------------------------------------------------ SIS

class SisPatch(BaseModel):
    talk_date: dt.date | None = None
    talk_with: str | None = Field(None, max_length=160)
    fields: dict[str, str] | None = None
    reviewed: dict[str, bool] | None = None
    matrix: dict[str, Any] | None = None


class ApplyIn(BaseModel):
    note_id: str


class SuggestIn(BaseModel):
    field: Literal["b", "tf1", "tf2", "tf3", "tf4", "tf5", "tf6"]


def _sis_out(c, row: Any) -> dict[str, Any]:
    out = dict(row)
    fields = loads(out["fields"], {})
    reviewed = loads(out["reviewed"], {})
    sources = loads(out["sources"], {})
    out["fields"] = {f: fields.get(f) or "" for f in FIELDS}
    out["reviewed"] = {f: bool(reviewed.get(f)) for f in FIELDS}
    out["sources"] = {f: sources.get(f) or [] for f in FIELDS}
    out["matrix"] = sis_logic.clean_matrix(loads(out["matrix"], {}))
    names = user_names(c, out["created_by"], out["approved_by"], out["updated_by"])
    out["created_by_name"] = names.get(out["created_by"], "")
    out["approved_by_name"] = names.get(out["approved_by"] or "", "")
    out["updated_by_name"] = names.get(out["updated_by"] or "", "")
    return out


def _sis_or_404(c, ctx: Ctx, sis_id: str) -> dict[str, Any]:
    need_type(ctx, "facility")
    row = c.execute("SELECT * FROM sis WHERE id = ? AND facility_id = ?", (sis_id, ctx.org_id)).fetchone()
    if row is None:
        raise HTTPException(404, "SIS nicht gefunden.")
    return _sis_out(c, row)


def _draft_or_409(c, ctx: Ctx, sis_id: str) -> dict[str, Any]:
    sis = _sis_or_404(c, ctx, sis_id)
    if sis["status"] != "draft":
        raise HTTPException(409, "Diese Fassung ist freigegeben und unveränderlich. Bitte eine neue Fassung anlegen.")
    return sis


def _save(c, ctx: Ctx, sis: dict[str, Any]) -> None:
    c.execute(
        "UPDATE sis SET talk_date = ?, talk_with = ?, fields = ?, reviewed = ?, sources = ?, matrix = ?, "
        "updated_by = ?, updated_at = ? WHERE id = ?",
        (sis["talk_date"], sis["talk_with"], dumps(sis["fields"]), dumps(sis["reviewed"]), dumps(sis["sources"]),
         dumps(sis["matrix"]), ctx.user_id, now(), sis["id"]),
    )


@router.get("/residents/{resident_id}/sis")
def sis_overview(resident_id: str, ctx: Ctx = Depends(auth)):
    with ro() as c:
        facility_resident(c, ctx, resident_id)
        rows = [_sis_out(c, r) for r in c.execute(
            "SELECT * FROM sis WHERE resident_id = ? ORDER BY version DESC", (resident_id,))]
    draft = next((r for r in rows if r["status"] == "draft"), None)
    approved = next((r for r in rows if r["status"] == "approved"), None)
    versions = [{"id": r["id"], "version": r["version"], "status": r["status"], "talk_date": r["talk_date"],
                 "approved_at": r["approved_at"], "approved_by_name": r["approved_by_name"]} for r in rows]
    return {"draft": draft, "approved": approved, "versions": versions}


@router.post("/residents/{resident_id}/sis/draft")
def create_draft(resident_id: str, ctx: Ctx = Depends(auth)):
    """Legt einen Entwurf an. Gibt es eine freigegebene Fassung, wird sie fortgeschrieben."""
    with tx() as c:
        res = facility_resident(c, ctx, resident_id)
        if not res["active"]:
            raise HTTPException(409, "Die Bewohner*in ist nicht mehr aktiv.")
        existing = c.execute("SELECT * FROM sis WHERE resident_id = ? AND status = 'draft'", (resident_id,)).fetchone()
        if existing is not None:
            return _sis_out(c, existing)
        last = c.execute("SELECT * FROM sis WHERE resident_id = ? ORDER BY version DESC LIMIT 1", (resident_id,)).fetchone()
        sid, ts = new_id(), now()
        version = (last["version"] + 1) if last else 1
        fields = loads(last["fields"], {}) if last else {}
        sources = loads(last["sources"], {}) if last else {}
        matrix = sis_logic.clean_matrix(loads(last["matrix"], {})) if last else sis_logic.empty_matrix()
        c.execute(
            "INSERT INTO sis(id, resident_id, facility_id, version, status, talk_date, talk_with, fields, reviewed, "
            "sources, matrix, created_by, created_at, updated_at) VALUES (?,?,?,?,'draft',?,?,?,?,?,?,?,?,?)",
            (sid, resident_id, ctx.org_id, version, None, last["talk_with"] if last else "", dumps(fields),
             dumps({}), dumps(sources), dumps(matrix), ctx.user_id, ts, ts),
        )
        audit.log(c, ctx, "sis.draft", "sis", sid, f"Fassung {version}")
        return _sis_or_404(c, ctx, sid)


@router.get("/sis/{sis_id}")
def get_sis(sis_id: str, ctx: Ctx = Depends(auth)):
    with ro() as c:
        return _sis_or_404(c, ctx, sis_id)


@router.patch("/sis/{sis_id}")
def update_sis(sis_id: str, body: SisPatch, ctx: Ctx = Depends(auth)):
    data = body.model_dump(exclude_unset=True)
    is_pfk = ctx.role in PFK_ROLES
    with tx() as c:
        sis = _draft_or_409(c, ctx, sis_id)
        if "talk_date" in data:
            if data["talk_date"] and data["talk_date"] > today():
                raise HTTPException(422, "Das Gesprächsdatum liegt in der Zukunft.")
            sis["talk_date"] = data["talk_date"].isoformat() if data["talk_date"] else None
        if data.get("talk_with") is not None:
            sis["talk_with"] = data["talk_with"].strip()
        for field, text in (data.get("fields") or {}).items():
            if field not in FIELDS:
                raise HTTPException(422, f"Unbekanntes Feld: {field}")
            if len(text) > MAX_FIELD_CHARS:
                raise HTTPException(422, f"Der Text ist zu lang (höchstens {MAX_FIELD_CHARS} Zeichen).")
            if text.strip() != sis["fields"][field].strip():
                sis["reviewed"][field] = False  # geänderter Text ist wieder ungeprüft
            sis["fields"][field] = text.strip()
        if data.get("reviewed"):
            if not is_pfk:
                raise HTTPException(403, "„Fachlich geprüft“ kann nur eine Pflegefachkraft setzen (§ 4 PflBG).")
            for field, flag in data["reviewed"].items():
                if field not in FIELDS:
                    raise HTTPException(422, f"Unbekanntes Feld: {field}")
                sis["reviewed"][field] = bool(flag) and bool(sis["fields"][field].strip())
        if data.get("matrix") is not None:
            if not is_pfk:
                raise HTTPException(403, "Die Risikoeinschätzung ist Pflegefachkräften vorbehalten (§ 4 PflBG).")
            sis["matrix"] = sis_logic.clean_matrix(data["matrix"])
        _save(c, ctx, sis)
        return _sis_or_404(c, ctx, sis_id)


@router.post("/sis/{sis_id}/apply-note")
def apply_note(sis_id: str, body: ApplyIn, ctx: Ctx = Depends(auth)):
    """Übernimmt die zugeordneten Sätze einer Notiz in die Felder – mit Quellenangabe."""
    with tx() as c:
        sis = _draft_or_409(c, ctx, sis_id)
        note = _note_or_404(c, ctx, body.note_id)
        if note["resident_id"] != sis["resident_id"]:
            raise HTTPException(422, "Die Notiz gehört zu einer anderen Person.")
        if note["status"] == "used":
            raise HTTPException(409, "Diese Notiz wurde bereits übernommen.")
        if any(not s["field"] for s in note["segments"]):
            raise HTTPException(409, "Bitte zuerst alle Sätze zuordnen (oder als „nicht verwenden“ markieren).")
        taken = 0
        for field in FIELDS:
            picked = [s for s in note["segments"] if s["field"] == field]
            if not picked:
                continue
            addition = " ".join(s["text"] for s in picked)
            current = sis["fields"][field].strip()
            sis["fields"][field] = f"{current}\n{addition}" if current else addition
            sis["reviewed"][field] = False
            sis["sources"][field] = sis["sources"][field] + [
                {"note_id": note["id"], "i": s["i"], "text": s["text"], "by": s.get("by")} for s in picked]
            taken += len(picked)
        if taken == 0:
            raise HTTPException(409, "In dieser Notiz ist kein Satz einem SIS-Feld zugeordnet.")
        _save(c, ctx, sis)
        c.execute("UPDATE voice_notes SET status = 'used', used_in_sis = ?, updated_at = ? WHERE id = ?",
                  (sis_id, now(), note["id"]))
        audit.log(c, ctx, "sis.apply_note", "sis", sis_id, f"{taken} Sätze")
        return _sis_or_404(c, ctx, sis_id)


@router.post("/sis/{sis_id}/suggest")
def suggest_wording(sis_id: str, body: SuggestIn, ctx: Ctx = Depends(auth)):
    """Formulierungshilfe: ordnet den Feldtext sprachlich. Speichert nichts."""
    with ro() as c:
        sis = _draft_or_409(c, ctx, sis_id)
    text = sis["fields"][body.field].strip()
    if not text:
        raise HTTPException(409, "In diesem Feld steht noch kein Text.")
    try:
        suggestion, flagged, missing = sis_logic.suggest(body.field, text)
    except llm.LLMUnavailable as exc:
        raise HTTPException(503, f"{exc} Die Formulierungshilfe ist optional – der Text lässt sich direkt bearbeiten.") from exc
    if not suggestion:
        raise HTTPException(502, "Das Sprachmodell hat keinen Text geliefert.")
    return {"field": body.field, "source": text, "suggestion": suggestion, "flagged": flagged,
            "dropped": missing["dropped"], "added": missing["added"], "moved": missing["moved"],
            "unquoted": missing["quotes"], "model": settings.llm_model}


@router.get("/sis/{sis_id}/check")
def check_sis(sis_id: str, ctx: Ctx = Depends(auth)):
    """„Was fehlt?“ – Prüfliste vor der Freigabe."""
    with ro() as c:
        sis = _sis_or_404(c, ctx, sis_id)
        notes = _notes_of(c, sis["resident_id"])
    return sis_logic.gap_check(sis, notes)


@router.post("/sis/{sis_id}/approve")
def approve_sis(sis_id: str, ctx: Ctx = Depends(auth)):
    need_pfk(ctx)
    with tx() as c:
        sis = _draft_or_409(c, ctx, sis_id)
        check = sis_logic.gap_check(sis, [])
        if not check["ready"]:
            first = [i["text"] for i in check["items"] if i["level"] == "required"][:3]
            raise HTTPException(409, "Freigabe noch nicht möglich: " + " ".join(first))
        ts = now()
        c.execute("UPDATE sis SET status = 'approved', approved_by = ?, approved_at = ?, updated_by = ?, updated_at = ? "
                  "WHERE id = ?", (ctx.user_id, ts, ctx.user_id, ts, sis_id))
        audit.log(c, ctx, "sis.approve", "sis", sis_id, f"Fassung {sis['version']}")
        return _sis_or_404(c, ctx, sis_id)


@router.delete("/sis/{sis_id}")
def discard_draft(sis_id: str, ctx: Ctx = Depends(auth)):
    """Verwirft einen Entwurf. Die verwendeten Notizen werden wieder frei."""
    need_pfk(ctx)
    with tx() as c:
        sis = _draft_or_409(c, ctx, sis_id)
        c.execute("UPDATE voice_notes SET status = 'classified', used_in_sis = NULL, updated_at = ? WHERE used_in_sis = ?",
                  (now(), sis_id))
        c.execute("DELETE FROM sis WHERE id = ?", (sis_id,))
        audit.log(c, ctx, "sis.discard", "sis", sis_id, f"Fassung {sis['version']}")
    return {"ok": True}
