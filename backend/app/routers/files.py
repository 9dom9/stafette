"""Anhänge an Rückfragen und der Live-Strom.

Anhänge
-------
Erlaubt sind PDF, PNG und JPG bis ``STAFETTE_MAX_ATTACHMENT_MB``. Geprüft wird
nicht nur die Endung, sondern auch der Dateianfang. Ablauf: Datei für einen
Vorgang hochladen → ID mit der Rückfrage abschicken. Öffnen dürfen nur
Absender- und Empfängerorganisation der Rückfrage, solange sie den Vorgang
sehen und – bei Praxis und Apotheke – die Einwilligung besteht. Jedes Öffnen
steht im Protokoll; der Dateiname nicht, er kann Gesundheitsangaben enthalten.
"""
from __future__ import annotations

import datetime as dt
import re
import secrets
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from starlette.concurrency import run_in_threadpool

from .. import audit, realtime
from ..config import settings
from ..db import iso, now, tx, utcnow
from ..security import COOKIE, Ctx, auth, session_alive, token_hash
from . import appointments, rx

router = APIRouter(prefix="/api")

TYPES = {
    ".pdf": ("application/pdf", (b"%PDF-",)),
    ".png": ("image/png", (b"\x89PNG\r\n\x1a\n",)),
    ".jpg": ("image/jpeg", (b"\xff\xd8\xff",)),
    ".jpeg": ("image/jpeg", (b"\xff\xd8\xff",)),
}
MAX_PENDING = 6              # hochgeladen, aber noch nicht verschickt – pro Person
PENDING_HOURS = 2            # danach werden nicht verschickte Anhänge gelöscht


def folder() -> Path:
    return settings.data_dir / "anhaenge"


def _safe_name(name: str, suffix: str) -> str:
    stem = Path(name or "").stem
    stem = re.sub(r"[^\w .,()+-]", "_", stem, flags=re.UNICODE).strip(" ._") or "Anhang"
    return stem[:100] + (".jpg" if suffix == ".jpeg" else suffix)


def _vorgang(c, ctx: Ctx, entity: str, entity_id: str, *, for_upload: bool) -> dict[str, Any]:
    """Darf diese Person den Vorgang sehen – und für Praxis/Apotheke: besteht die Einwilligung noch?"""
    if entity == "rx":
        r = rx._load(c, ctx, entity_id)
        if for_upload and (r["status"] in rx.FINAL or r["status"] == "draft"):
            raise HTTPException(409, "Zu diesem Vorgang sind keine Rückfragen mehr möglich.")
        if ctx.org_type != "facility" and ctx.org_id in rx._revoked(c, r):
            raise HTTPException(409, "Die Einwilligung der Bewohner*in für Ihre Organisation ist widerrufen. "
                                     "Anhänge lassen sich nicht mehr öffnen.")
        return r
    if entity == "appt":
        a = appointments._load(c, ctx, entity_id)
        if for_upload:
            appointments._refuse(c, ctx, a, "message", "Zu diesem Termin sind keine Rückfragen mehr möglich.")
        if ctx.org_type != "facility" and appointments._revoked(c, a):
            raise HTTPException(409, "Die Einwilligung der Bewohner*in für Ihre Organisation ist widerrufen. "
                                     "Anhänge lassen sich nicht mehr öffnen.")
        return a
    raise HTTPException(422, "Anhänge gibt es nur bei Rezeptanforderungen und Terminen.")


def _cleanup(c) -> list[str]:
    """Nicht verschickte Anhänge nach einiger Zeit entfernen. Gibt die zu löschenden Dateien zurück."""
    cutoff = iso(utcnow() - dt.timedelta(hours=PENDING_HOURS))
    rows = c.execute("SELECT id, storage_name FROM attachments WHERE message_id IS NULL AND created_at < ?",
                     (cutoff,)).fetchall()
    for row in rows:
        c.execute("DELETE FROM attachments WHERE id = ?", (row["id"],))
    return [row["storage_name"] for row in rows]


@router.post("/attachments")
def upload(file: UploadFile = File(...), entity: str = Form(...), entity_id: str = Form(...),
           ctx: Ctx = Depends(auth)):
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in TYPES:
        raise HTTPException(422, "Erlaubt sind PDF-, PNG- und JPG-Dateien.")
    mime, magics = TYPES[suffix]

    # Erst prüfen, ob die Person hier überhaupt etwas anhängen darf – dann die Datei lesen.
    with tx() as c:
        _vorgang(c, ctx, entity, entity_id, for_upload=True)
        pending = c.execute("SELECT COUNT(*) AS n FROM attachments WHERE uploaded_by = ? AND message_id IS NULL",
                            (ctx.user_id,)).fetchone()["n"]
        stale = _cleanup(c)
    for name in stale:
        (folder() / name).unlink(missing_ok=True)
    if pending >= MAX_PENDING:
        raise HTTPException(429, "Es liegen schon mehrere Anhänge bereit, die noch nicht verschickt sind. "
                                 "Bitte erst die Rückfrage abschicken.")

    aid = secrets.token_hex(8)
    storage = f"{aid}{'.jpg' if suffix == '.jpeg' else suffix}"
    folder().mkdir(parents=True, exist_ok=True)
    target = folder() / storage
    limit = settings.max_attachment_mb * 1024 * 1024
    size, head = 0, b""
    try:
        with target.open("xb") as out:
            while chunk := file.file.read(256 * 1024):
                if not head:
                    head = chunk[:16]
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, f"Die Datei ist größer als {settings.max_attachment_mb} MB.")
                out.write(chunk)
        if size == 0:
            raise HTTPException(422, "Die Datei ist leer.")
        if not head.startswith(magics):
            raise HTTPException(422, "Der Inhalt passt nicht zur Dateiendung. Erlaubt sind echte PDF-, PNG- und JPG-Dateien.")
        name = _safe_name(file.filename or "", suffix)
        with tx() as c:
            c.execute(
                "INSERT INTO attachments(id, entity, entity_id, message_id, org_id, uploaded_by, filename, mime_type, "
                "size_bytes, storage_name, created_at) VALUES (?,?,?,NULL,?,?,?,?,?,?,?)",
                (aid, entity, entity_id, ctx.org_id, ctx.user_id, name, mime, size, storage, now()),
            )
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    return {"id": aid, "filename": name, "mime_type": mime, "size_bytes": size}


@router.delete("/attachments/{att_id}")
def discard(att_id: str, ctx: Ctx = Depends(auth)):
    """Einen hochgeladenen, aber noch nicht verschickten Anhang wieder entfernen."""
    with tx() as c:
        row = c.execute("SELECT storage_name FROM attachments WHERE id = ? AND uploaded_by = ? AND message_id IS NULL",
                        (att_id, ctx.user_id)).fetchone()
        if row is None:
            raise HTTPException(404, "Anhang nicht gefunden.")
        c.execute("DELETE FROM attachments WHERE id = ?", (att_id,))
    (folder() / row["storage_name"]).unlink(missing_ok=True)
    return {"ok": True}


@router.get("/attachments/{att_id}")
def download(att_id: str, ctx: Ctx = Depends(auth)):
    with tx() as c:
        row = c.execute(
            "SELECT a.*, m.from_org, m.to_org FROM attachments a JOIN messages m ON m.id = a.message_id "
            "WHERE a.id = ?", (att_id,),
        ).fetchone()
        if row is None or ctx.org_id not in (row["from_org"], row["to_org"]):
            raise HTTPException(404, "Anhang nicht gefunden.")
        v = _vorgang(c, ctx, row["entity"], row["entity_id"], for_upload=False)
        audit.log(c, ctx, f"{row['entity']}.attachment_open", row["entity"], row["entity_id"],
                  f"{v['number']}, Anhang geöffnet", orgs=[row["from_org"], row["to_org"]], notify=False)
    path = folder() / row["storage_name"]
    if not path.is_file():
        raise HTTPException(404, "Die Datei ist nicht mehr vorhanden.")
    return FileResponse(path, media_type=row["mime_type"], filename=row["filename"],
                        content_disposition_type="attachment")


# ------------------------------------------------------------------ Live

@router.get("/events")
async def events(request: Request, ctx: Ctx = Depends(auth)):
    th = token_hash(request.cookies.get(COOKIE, ""))
    try:
        sub = realtime.subscribe(ctx.org_id, ctx.user_id, th)
    except realtime.TooManyStreams:
        raise HTTPException(429, "Zu viele offene Fenster mit Live-Anzeige.")

    async def still_valid() -> bool:
        return await run_in_threadpool(session_alive, th, ctx.user_id)

    return StreamingResponse(
        realtime.stream(sub, request.is_disconnected, still_valid),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
