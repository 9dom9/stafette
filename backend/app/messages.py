"""Rückfragen zu einem Vorgang (Rezeptanforderung oder Termin).

Eine Nachricht geht immer von einer Organisation an genau eine andere.
Die dritte Partei eines Vorgangs sieht sie nicht – auch nicht ihre Anhänge.
"""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from .db import many, new_id, now
from .security import Ctx


MAX_ATTACHMENTS = 3


def post(conn, ctx: Ctx, entity: str, entity_id: str, to_org: str, text: str, needs_reply: bool,
         attachment_ids: list[str] | None = None) -> str:
    text = text.strip()
    att_ids = list(dict.fromkeys(attachment_ids or []))
    if not text and not att_ids:
        raise HTTPException(422, "Die Nachricht ist leer.")
    if len(att_ids) > MAX_ATTACHMENTS:
        raise HTTPException(422, f"Höchstens {MAX_ATTACHMENTS} Anhänge pro Nachricht.")
    if to_org == ctx.org_id:
        raise HTTPException(422, "Empfänger ist die eigene Organisation.")
    ts = now()
    # Wer antwortet, erledigt damit offene Rückfragen der Gegenseite.
    conn.execute(
        "UPDATE messages SET resolved_at = ? WHERE entity = ? AND entity_id = ? "
        "AND from_org = ? AND to_org = ? AND needs_reply = 1 AND resolved_at IS NULL",
        (ts, entity, entity_id, to_org, ctx.org_id),
    )
    mid = new_id()
    conn.execute(
        "INSERT INTO messages(id, entity, entity_id, from_org, from_user, to_org, text, needs_reply, created_at) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        (mid, entity, entity_id, ctx.org_id, ctx.user_id, to_org, text, 1 if needs_reply else 0, ts),
    )
    for aid in att_ids:
        # Nur eigene, noch nicht verschickte Anhänge, hochgeladen genau für diesen Vorgang.
        bound = conn.execute(
            "UPDATE attachments SET message_id = ? WHERE id = ? AND uploaded_by = ? AND org_id = ? "
            "AND entity = ? AND entity_id = ? AND message_id IS NULL",
            (mid, aid, ctx.user_id, ctx.org_id, entity, entity_id),
        ).rowcount
        if not bound:
            raise HTTPException(422, "Ein Anhang ist ungültig oder schon verschickt. Bitte neu auswählen.")
    return mid


def attachment_note(attachment_ids: list[str] | None) -> str:
    """Für den Protokolltext: wie viele Anhänge, ohne Dateinamen (die können Gesundheitsangaben enthalten)."""
    n = len(set(attachment_ids or []))
    return "" if not n else (", mit Anhang" if n == 1 else f", mit {n} Anhängen")


def list_for(conn, ctx: Ctx, entity: str, entity_id: str) -> list[dict[str, Any]]:
    rows = many(conn.execute(
        "SELECT m.id, m.text, m.needs_reply, m.resolved_at, m.created_at, m.from_org, m.to_org, "
        "u.display_name AS from_name, fo.name AS from_org_name, t.name AS to_org_name "
        "FROM messages m JOIN users u ON u.id = m.from_user "
        "JOIN orgs fo ON fo.id = m.from_org JOIN orgs t ON t.id = m.to_org "
        "WHERE m.entity = ? AND m.entity_id = ? AND (m.from_org = ? OR m.to_org = ?) "
        "ORDER BY m.created_at, m.rowid",
        (entity, entity_id, ctx.org_id, ctx.org_id),
    ))
    files: dict[str, list[dict[str, Any]]] = {}
    if rows:
        marks = ",".join("?" * len(rows))
        for att in many(conn.execute(
            f"SELECT id, message_id, filename, mime_type, size_bytes FROM attachments "
            f"WHERE message_id IN ({marks}) ORDER BY created_at, rowid",
            [r["id"] for r in rows],
        )):
            files.setdefault(att.pop("message_id"), []).append(att)
    for row in rows:
        row["attachments"] = files.get(row["id"], [])
        row["mine"] = row["from_org"] == ctx.org_id
        row["open_for_me"] = bool(row["needs_reply"]) and row["resolved_at"] is None and row["to_org"] == ctx.org_id
    return rows


def open_counts(conn, org_id: str, entity: str) -> dict[str, int]:
    """Vorgänge, bei denen die Organisation eine Antwort schuldet."""
    return {r["entity_id"]: r["n"] for r in conn.execute(
        "SELECT entity_id, COUNT(*) AS n FROM messages WHERE entity = ? AND to_org = ? "
        "AND needs_reply = 1 AND resolved_at IS NULL GROUP BY entity_id",
        (entity, org_id),
    )}
