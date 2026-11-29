"""Gemeinsame Zugriffsprüfungen und kleine Lese-Helfer.

Grundsatz: Eine Organisation sieht nur eigene Daten. Praxis und Apotheke
sehen von Bewohner*innen ausschließlich einen knappen Stammdatensatz – und
auch den nur, wenn eine gültige Einwilligung für genau diese Organisation
dokumentiert ist.
"""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from .db import one
from .security import Ctx

ORG_PUBLIC = ("id", "type", "name", "specialty", "street", "zip", "city", "phone", "fax", "kim")
RESIDENT_BRIEF = ("id", "first_name", "last_name", "birth_date", "ward", "room",
                  "insurance_name", "insurance_no", "facility_id")


def org_brief(conn, org_id: str | None) -> dict[str, Any] | None:
    if not org_id:
        return None
    row = conn.execute("SELECT * FROM orgs WHERE id = ?", (org_id,)).fetchone()
    return {k: row[k] for k in ORG_PUBLIC} if row else None


# Nach einem Widerruf sieht die Praxis oder Apotheke nur noch, wer es war – keine aktuellen Angaben
# wie Zimmer oder Versicherung, die sich nach dem Widerruf geändert haben könnten (Art. 7 Abs. 3 DSGVO).
RESIDENT_IDENTITY = ("id", "first_name", "last_name", "birth_date", "facility_id")


def resident_brief(conn, resident_id: str | None, identity_only: bool = False) -> dict[str, Any] | None:
    if not resident_id:
        return None
    row = conn.execute("SELECT * FROM residents WHERE id = ?", (resident_id,)).fetchone()
    if row is None:
        return None
    keys = RESIDENT_IDENTITY if identity_only else RESIDENT_BRIEF
    return {k: (row[k] if k in keys else "") for k in RESIDENT_BRIEF}


def facility_resident(conn, ctx: Ctx, resident_id: str) -> dict[str, Any]:
    """Bewohner*in der eigenen Einrichtung oder 404."""
    if ctx.org_type != "facility":
        raise HTTPException(403, "Nur für Pflegeeinrichtungen.")
    row = conn.execute(
        "SELECT * FROM residents WHERE id = ? AND facility_id = ?", (resident_id, ctx.org_id)
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Bewohner*in nicht gefunden.")
    return dict(row)


def has_consent(conn, resident_id: str, org_id: str | None) -> bool:
    if not org_id:
        return False
    return conn.execute(
        "SELECT 1 FROM consents WHERE resident_id = ? AND org_id = ? AND revoked_at IS NULL",
        (resident_id, org_id),
    ).fetchone() is not None


def partnership(conn, facility_id: str, partner_id: str | None) -> dict[str, Any] | None:
    if not partner_id:
        return None
    return one(conn.execute(
        "SELECT p.*, o.type AS partner_type, o.name AS partner_name FROM partnerships p "
        "JOIN orgs o ON o.id = p.partner_id WHERE p.facility_id = ? AND p.partner_id = ?",
        (facility_id, partner_id),
    ).fetchone())


def need_partner(conn, facility_id: str, partner_id: str | None, partner_type: str) -> dict[str, Any]:
    link = partnership(conn, facility_id, partner_id)
    if link is None or link["partner_type"] != partner_type:
        label = "Praxis" if partner_type == "practice" else "Apotheke"
        raise HTTPException(422, f"Diese {label} ist nicht mit der Einrichtung verknüpft.")
    return link


def has_direct_route(conn, practice_id: str | None, pharmacy_id: str | None) -> bool:
    if not practice_id or not pharmacy_id:
        return False
    return conn.execute(
        "SELECT 1 FROM direct_routes WHERE practice_id = ? AND pharmacy_id = ?",
        (practice_id, pharmacy_id),
    ).fetchone() is not None


def user_names(conn, *user_ids: str | None) -> dict[str, str]:
    ids = [u for u in user_ids if u]
    if not ids:
        return {}
    marks = ",".join("?" * len(ids))
    return {r["id"]: r["display_name"]
            for r in conn.execute(f"SELECT id, display_name FROM users WHERE id IN ({marks})", ids)}


def full_name(row: dict[str, Any] | None) -> str:
    if not row:
        return ""
    return f"{row['last_name']}, {row['first_name']}"
