"""Protokoll mit Hash-Kette.

Jeder Eintrag enthält den Hash des vorherigen. Wird nachträglich eine Zeile
geändert oder gelöscht, passt die Kette nicht mehr – das zeigt ``verify``.
Ins Protokoll gehört, *was* mit *welchem Vorgang* geschah, aber kein
Gesundheitsdetail.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Iterable

from . import realtime
from .db import many, now

GENESIS = "0" * 64


def _digest(prev_hash: str, ts: str, org_id: str, user_id: str, actor: str, action: str,
            entity: str, entity_id: str, summary: str) -> str:
    payload = json.dumps(
        [prev_hash, ts, org_id, user_id, actor, action, entity, entity_id, summary],
        ensure_ascii=False, separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def log(conn, ctx, action: str, entity: str, entity_id: str = "", summary: str = "",
        orgs: Iterable[str | None] = (), notify: bool = True) -> None:
    """Hängt einen Eintrag an. Muss innerhalb einer ``tx()``-Transaktion laufen.

    Wer den Eintrag sehen darf, bekommt nach dem COMMIT auch einen Live-Hinweis
    (``notify=False`` für reines Lesen, etwa das Öffnen eines Anhangs).
    """
    ts = now()
    org_id = ctx.org_id if ctx else ""
    user_id = ctx.user_id if ctx else ""
    actor = f"{ctx.user['display_name']}, {ctx.org['name']}" if ctx else "System"
    visible = {o for o in orgs if o}
    if org_id:
        visible.add(org_id)
    visible_to = "," + ",".join(sorted(visible)) + "," if visible else ""
    prev = conn.execute("SELECT hash FROM audit ORDER BY id DESC LIMIT 1").fetchone()
    prev_hash = prev["hash"] if prev else GENESIS
    digest = _digest(prev_hash, ts, org_id, user_id, actor, action, entity, entity_id, summary)
    conn.execute(
        "INSERT INTO audit(ts, org_id, user_id, actor, action, entity, entity_id, summary, visible_to, prev_hash, hash) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (ts, org_id, user_id, actor, action, entity, entity_id, summary, visible_to, prev_hash, digest),
    )
    if notify and not action.startswith("auth."):
        realtime.queue(visible, entity, entity_id, ctx.org_type if ctx else "system", user_id)


def events_for(conn, entity: str, entity_id: str, org_id: str) -> list[dict[str, Any]]:
    """Verlauf eines Vorgangs – nur Einträge, die die anfragende Organisation sehen darf."""
    return many(conn.execute(
        "SELECT ts, actor, action, summary FROM audit "
        "WHERE entity = ? AND entity_id = ? AND visible_to LIKE ? ORDER BY id",
        (entity, entity_id, f"%,{org_id},%"),
    ))


def recent(conn, org_id: str, limit: int = 200) -> list[dict[str, Any]]:
    return many(conn.execute(
        "SELECT id, ts, actor, action, entity, entity_id, summary FROM audit "
        "WHERE visible_to LIKE ? ORDER BY id DESC LIMIT ?",
        (f"%,{org_id},%", limit),
    ))


def verify(conn) -> dict[str, Any]:
    """Rechnet die gesamte Kette nach."""
    prev_hash = GENESIS
    count = 0
    for row in conn.execute("SELECT * FROM audit ORDER BY id"):
        expected = _digest(prev_hash, row["ts"], row["org_id"] or "", row["user_id"] or "", row["actor"],
                           row["action"], row["entity"], row["entity_id"], row["summary"])
        if row["prev_hash"] != prev_hash or row["hash"] != expected:
            return {"ok": False, "count": count, "broken_at": row["id"]}
        prev_hash = row["hash"]
        count += 1
    return {"ok": True, "count": count, "broken_at": None}
