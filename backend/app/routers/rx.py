"""Rezeptanforderungen: Einrichtung → Praxis → Apotheke → Wareneingang.

Die Plattform koordiniert den Vorgang und zeigt allen Beteiligten denselben
Stand. Sie transportiert **keine** E-Rezepte: Verordnung, Signatur und Token
laufen weiterhin über die Telematikinfrastruktur (KIM, E-Rezept-Fachdienst).

Zustände:
  draft → requested → issued → at_pharmacy → in_progress → ready → delivered → completed
  Nebenwege: rejected (Praxis lehnt alles ab), cancelled (Einrichtung zieht zurück).
"""
from __future__ import annotations

import datetime as dt
import re
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import audit, messages
from ..access import (facility_resident, has_consent, has_direct_route, need_partner, org_brief, partnership,
                      resident_brief, user_names)
from ..db import many, new_id, next_number, now, ro, today, tx
from ..security import PFK_ROLES, Ctx, auth, need_pfk, need_role, need_type
from ..services import meds

router = APIRouter(prefix="/api/rx")

FINAL = ("completed", "rejected", "cancelled")
# Sieht aus wie ein E-Rezept-Token (Task-ID oder AccessCode) – so etwas speichert die Plattform nie.
_TOKEN_LIKE = re.compile(r"\$accept|\bac=[0-9a-fA-F]{16,}|Task/\d|\b[0-9a-f]{64}\b")


class ItemIn(BaseModel):
    medication_id: str
    packs: int = Field(1, ge=1, le=20)


class RxIn(BaseModel):
    resident_id: str
    practice_id: str
    pharmacy_id: str | None = None
    note: str = Field("", max_length=1000)
    items: list[ItemIn] = Field(min_length=1, max_length=20)


class RxPatch(BaseModel):
    pharmacy_id: str | None = None
    note: str | None = Field(None, max_length=1000)
    items: list[ItemIn] | None = Field(None, min_length=1, max_length=20)


class ReasonIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class DecisionItem(BaseModel):
    id: str
    decision: Literal["issued", "rejected"]
    note: str = Field("", max_length=500)


class DecideIn(BaseModel):
    items: list[DecisionItem] = Field(min_length=1)
    reference: str = Field("", max_length=200)


class ForwardIn(BaseModel):
    pharmacy_id: str | None = None


class PharmacyItem(BaseModel):
    id: str
    status: Literal["open", "available", "unavailable"]
    note: str = Field("", max_length=500)


class PharmacyIn(BaseModel):
    step: Literal["update", "accept", "ready", "deliver"]
    items: list[PharmacyItem] = Field(default_factory=list)
    planned_delivery: dt.date | None = None


class ReceiveItem(BaseModel):
    id: str
    packs: int = Field(ge=0, le=20)


class ReceiveIn(BaseModel):
    items: list[ReceiveItem] = Field(default_factory=list)


class MessageIn(BaseModel):
    to_org: str
    text: str = Field("", max_length=2000)
    needs_reply: bool = False
    attachment_ids: list[str] = Field(default_factory=list, max_length=3)


# ------------------------------------------------------------------- Helfer

def _visible(ctx: Ctx, r: dict[str, Any]) -> bool:
    if ctx.org_type == "facility":
        return r["facility_id"] == ctx.org_id
    if ctx.org_type == "practice":
        return r["practice_id"] == ctx.org_id and bool(r["released_at"])
    return r["pharmacy_id"] == ctx.org_id and bool(r["forwarded_at"])


def _load(c, ctx: Ctx, rx_id: str) -> dict[str, Any]:
    row = c.execute("SELECT * FROM rx_requests WHERE id = ?", (rx_id,)).fetchone()
    if row is None or not _visible(ctx, dict(row)):
        raise HTTPException(404, "Rezeptanforderung nicht gefunden.")
    return dict(row)


def _items(c, rx_id: str) -> list[dict[str, Any]]:
    return many(c.execute("SELECT * FROM rx_items WHERE request_id = ? ORDER BY rowid", (rx_id,)))


def _participants(r: dict[str, Any]) -> list[str]:
    """Organisationen, die den Vorgang im Moment sehen dürfen."""
    orgs = [r["facility_id"]]
    if r["released_at"]:
        orgs.append(r["practice_id"])
    if r["forwarded_at"] and r["pharmacy_id"]:
        orgs.append(r["pharmacy_id"])
    return orgs


def _set_items(c, rx_id: str, resident_id: str, items: list[ItemIn]) -> None:
    if len({i.medication_id for i in items}) != len(items):
        raise HTTPException(422, "Ein Medikament ist doppelt in der Anforderung.")
    c.execute("DELETE FROM rx_items WHERE request_id = ?", (rx_id,))
    for item in items:
        med = c.execute("SELECT * FROM medications WHERE id = ? AND resident_id = ? AND active = 1",
                        (item.medication_id, resident_id)).fetchone()
        if med is None:
            raise HTTPException(422, "Ein Medikament gehört nicht zum aktiven Medikationsplan dieser Person.")
        med = dict(med)
        c.execute(
            "INSERT INTO rx_items(id, request_id, medication_id, name, substance, strength, form, pzn, pack_size, "
            "pack_norm, unit, dosage, btm, paper_rx, packs) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (new_id(), rx_id, med["id"], med["name"], med["substance"], med["strength"], med["form"], med["pzn"],
             med["pack_size"], med["pack_norm"], med["unit"], meds.dose_text(med), med["btm"], med["paper_rx"],
             item.packs),
        )


def _resync_items(c, rx_id: str) -> None:
    """Vor der Freigabe: Positionen auf den aktuellen Stand des Medikationsplans bringen.

    Wurde ein Medikament nach Anlage des Entwurfs geändert (z. B. als BtM oder Papierrezept
    markiert, andere Packungsgröße), soll die Praxis den aktuellen Stand sehen.
    """
    for item in _items(c, rx_id):
        if not item["medication_id"]:
            continue
        med = c.execute("SELECT * FROM medications WHERE id = ?", (item["medication_id"],)).fetchone()
        if med is None or not med["active"]:
            raise HTTPException(409, f"„{item['name']}“ ist abgesetzt. Bitte aus der Anforderung entfernen.")
        med = dict(med)
        c.execute(
            "UPDATE rx_items SET name = ?, substance = ?, strength = ?, form = ?, pzn = ?, pack_size = ?, pack_norm = ?, "
            "unit = ?, dosage = ?, btm = ?, paper_rx = ? WHERE id = ?",
            (med["name"], med["substance"], med["strength"], med["form"], med["pzn"], med["pack_size"],
             med["pack_norm"], med["unit"], meds.dose_text(med), med["btm"], med["paper_rx"], item["id"]),
        )


def _need_consent(c, ctx: Ctx, r: dict[str, Any]) -> None:
    if ctx.org_type != "facility" and ctx.org_id in _revoked(c, r):
        raise HTTPException(409, "Die Einwilligung der Bewohner*in für Ihre Organisation ist widerrufen. "
                                 "Der Vorgang bleibt nur zur Ansicht.")


def _checks(resident: dict[str, Any], items: list[dict[str, Any]], consent_practice: bool,
            pharmacy: dict[str, Any] | None, consent_pharmacy: bool) -> list[dict[str, Any]]:
    """Vollständigkeit: Was die Praxis braucht, um ohne Rückruf zu verordnen."""
    checks: list[dict[str, Any]] = []

    def add(ok: bool, label: str, level: str = "required") -> None:
        checks.append({"ok": bool(ok), "label": label, "level": level})

    add(bool(resident["insurance_name"].strip()), "Krankenkasse angegeben")
    add(bool(resident["insurance_no"].strip()), "Versichertennummer angegeben")
    add(consent_practice, "Einwilligung für die Praxis dokumentiert")
    for item in items:
        label = item["name"]
        add(bool(item["strength"].strip()), f"{label}: Wirkstärke angegeben")
        add(bool(item["form"].strip()), f"{label}: Darreichungsform angegeben")
        add(item["pack_size"] is not None or bool(item["pack_norm"].strip()), f"{label}: Packungsgröße angegeben")
        add(bool(item["pzn"].strip()), f"{label}: PZN angegeben", "hint")
        if item["btm"]:
            add(False, f"{label}: Betäubungsmittel – Papier-BtM-Rezept, das Original muss in die Apotheke", "info")
        elif item["paper_rx"]:
            add(False, f"{label}: nur auf Papierrezept (Muster 16) – das Original muss in die Apotheke", "info")
    if pharmacy:
        add(consent_pharmacy, f"Einwilligung für {pharmacy['name']} dokumentiert", "hint")
    else:
        add(False, "Keine Apotheke gewählt – nach der Verordnung selbst weitergeben oder abholen", "info")
    return checks


def _revoked(c, r: dict[str, Any]) -> list[str]:
    """Beteiligte Praxis oder Apotheke, für die die Einwilligung inzwischen fehlt."""
    out = []
    if r["released_at"] and not has_consent(c, r["resident_id"], r["practice_id"]):
        out.append(r["practice_id"])
    if r["forwarded_at"] and r["pharmacy_id"] and not has_consent(c, r["resident_id"], r["pharmacy_id"]):
        out.append(r["pharmacy_id"])
    return out


def _actions(ctx: Ctx, r: dict[str, Any], revoked: list[str] = ()) -> list[str]:
    """Was die anfragende Person jetzt tun darf. Ohne Einwilligung handelt Praxis oder Apotheke nicht mehr."""
    status, out = r["status"], []
    is_pfk = ctx.role in PFK_ROLES
    if ctx.org_type != "facility" and ctx.org_id in revoked:
        return []
    if ctx.org_type == "facility":
        if status == "draft":
            out += ["edit", "cancel"] + (["release"] if is_pfk else [])
        elif status == "requested" and is_pfk:
            out.append("cancel")
        elif status == "issued" and is_pfk:
            # Die Verordnung ist vor dem Widerruf entstanden: weitergeben oder abholen bleibt möglich.
            out += ["forward", "receive"] + (["cancel"] if revoked else [])
        elif status == "delivered" and is_pfk:
            out.append("receive")  # die Ware ist da – sie wird eingebucht, nicht zurückgezogen
        elif revoked and status in ("at_pharmacy", "in_progress", "ready") and is_pfk:
            out.append("cancel")
    elif ctx.org_type == "practice":
        if status == "requested" and ctx.role == "arzt":
            out.append("decide")
    elif ctx.org_type == "pharmacy":
        if status == "at_pharmacy":
            out += ["accept", "ready"]
        elif status == "in_progress":
            out += ["update", "ready"]
        elif status == "ready":
            out += ["update", "deliver"]
    if status not in FINAL and status != "draft":
        # Nur, wenn es noch jemanden mit gültiger Einwilligung gibt, an den man schreiben kann.
        if any(o != ctx.org_id and o not in revoked for o in _participants(r)):
            out.append("message")
    return out


def _detail(c, ctx: Ctx, r: dict[str, Any]) -> dict[str, Any]:
    items = _items(c, r["id"])
    out = dict(r)
    if ctx.org_type == "pharmacy":
        # Die Apotheke sieht nur, was tatsächlich verordnet wurde – und nicht die Notiz an die Praxis.
        items = [i for i in items if i["practice_status"] == "issued"]
        for item in items:
            item["practice_note"] = ""
        out["note"] = ""
    out["items"] = items
    revoked_now = _revoked(c, r)
    out["resident"] = resident_brief(c, r["resident_id"],
                                     identity_only=ctx.org_type != "facility" and ctx.org_id in revoked_now)
    out["facility"] = org_brief(c, r["facility_id"])
    out["practice"] = org_brief(c, r["practice_id"])
    out["pharmacy"] = org_brief(c, r["pharmacy_id"])
    live = [i for i in items if i["practice_status"] != "rejected"]
    out["has_btm"] = any(i["btm"] for i in live)
    out["has_paper"] = any(i["btm"] or i["paper_rx"] for i in live)
    # BtM-Rezepte gelten am Ausstellungstag und sieben Tage danach.
    out["btm_deadline"] = None
    if out["has_btm"] and r["decided_at"] and r["status"] in ("issued", "at_pharmacy", "in_progress", "ready"):
        issued_on = dt.datetime.strptime(r["decided_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
        out["btm_deadline"] = (issued_on.astimezone().date() + dt.timedelta(days=7)).isoformat()
    out["messages"] = messages.list_for(c, ctx, "rx", r["id"])
    out["events"] = audit.events_for(c, "rx", r["id"], ctx.org_id)
    revoked = _revoked(c, r)
    out["consent_revoked"] = [org_brief(c, o)["name"] for o in revoked] if ctx.org_type == "facility" else bool(
        ctx.org_id in revoked)
    out["actions"] = _actions(ctx, r, revoked)
    out["participants"] = [org_brief(c, o) for o in _participants(r) if o != ctx.org_id]
    names = user_names(c, r["created_by"], r["released_by"], r["decided_by"], r["received_by"])
    out["names"] = {k: names.get(r[k] or "", "") for k in ("created_by", "released_by", "decided_by", "received_by")}
    if ctx.org_type == "facility":
        full = c.execute("SELECT * FROM residents WHERE id = ?", (r["resident_id"],)).fetchone()
        consent_practice = has_consent(c, r["resident_id"], r["practice_id"])
        consent_pharmacy = has_consent(c, r["resident_id"], r["pharmacy_id"])
        out["checks"] = _checks(dict(full), items, consent_practice, out["pharmacy"], consent_pharmacy)
        link = partnership(c, r["facility_id"], r["pharmacy_id"])
        out["direct_possible"] = bool(
            link and link["supply_contract"] and consent_pharmacy and not out["has_paper"]
            and has_direct_route(c, r["practice_id"], r["pharmacy_id"]))
    return out


def _direct_allowed(c, r: dict[str, Any]) -> bool:
    """Direktweg Praxis → Apotheke: Heimversorgungsvertrag, Absprache und Einwilligung müssen vorliegen."""
    link = partnership(c, r["facility_id"], r["pharmacy_id"])
    return bool(link and link["partner_type"] == "pharmacy" and link["supply_contract"]
                and has_consent(c, r["resident_id"], r["pharmacy_id"])
                and has_direct_route(c, r["practice_id"], r["pharmacy_id"]))


# ---------------------------------------------------------------- Endpunkte

@router.get("")
def list_rx(scope: Literal["open", "all"] = "open", resident_id: str | None = None, ctx: Ctx = Depends(auth)):
    with ro() as c:
        if ctx.org_type == "facility":
            where, params = "r.facility_id = ?", [ctx.org_id]
        elif ctx.org_type == "practice":
            where, params = "r.practice_id = ? AND r.released_at IS NOT NULL", [ctx.org_id]
        else:
            where, params = "r.pharmacy_id = ? AND r.forwarded_at IS NOT NULL", [ctx.org_id]
        if scope == "open":
            where += " AND r.status NOT IN ('completed','rejected','cancelled')"
        if resident_id:
            where += " AND r.resident_id = ?"
            params.append(resident_id)
        rows = many(c.execute(
            "SELECT r.id, r.number, r.status, r.route, r.created_at, r.updated_at, r.planned_delivery, "
            "r.practice_id, r.pharmacy_id, r.released_at, r.forwarded_at, r.resident_id, res.first_name, res.last_name, res.room, res.ward, "
            "f.name AS facility_name, p.name AS practice_name, a.name AS pharmacy_name "
            "FROM rx_requests r JOIN residents res ON res.id = r.resident_id "
            "JOIN orgs f ON f.id = r.facility_id JOIN orgs p ON p.id = r.practice_id "
            f"LEFT JOIN orgs a ON a.id = r.pharmacy_id WHERE {where} ORDER BY r.updated_at DESC LIMIT 300",
            params,
        ))
        open_replies = messages.open_counts(c, ctx.org_id, "rx")
        for row in rows:
            items = _items(c, row["id"])
            if ctx.org_type == "pharmacy":
                items = [i for i in items if i["practice_status"] == "issued"]
            row["items"] = [{"name": i["name"], "strength": i["strength"], "packs": i["packs"], "btm": i["btm"],
                             "paper_rx": i["paper_rx"],
                             "practice_status": i["practice_status"], "pharmacy_status": i["pharmacy_status"]}
                            for i in items]
            live = [i for i in items if i["practice_status"] != "rejected"]
            row["has_btm"] = any(i["btm"] for i in live)
            row["has_paper"] = any(i["btm"] or i["paper_rx"] for i in live)
            revoked = _revoked(c, row)
            row["consent_revoked"] = bool(revoked) if ctx.org_type == "facility" else ctx.org_id in revoked
            if ctx.org_type != "facility" and row["consent_revoked"]:
                row["room"] = row["ward"] = ""
            row["open_reply"] = open_replies.get(row["id"], 0)
        return rows


@router.post("")
def create_rx(body: RxIn, ctx: Ctx = Depends(auth)):
    """Legt einen Entwurf an. Jede Pflegekraft darf Bedarf melden; frei gibt die Pflegefachkraft."""
    need_type(ctx, "facility")
    with tx() as c:
        res = facility_resident(c, ctx, body.resident_id)
        if not res["active"]:
            raise HTTPException(409, "Die Bewohner*in ist nicht mehr aktiv.")
        need_partner(c, ctx.org_id, body.practice_id, "practice")
        if body.pharmacy_id:
            need_partner(c, ctx.org_id, body.pharmacy_id, "pharmacy")
        rx_id, ts = new_id(), now()
        number = next_number(c, "RA")
        c.execute(
            "INSERT INTO rx_requests(id, number, resident_id, facility_id, practice_id, pharmacy_id, status, note, "
            "created_by, created_at, updated_at) VALUES (?,?,?,?,?,?,'draft',?,?,?,?)",
            (rx_id, number, res["id"], ctx.org_id, body.practice_id, body.pharmacy_id or None, body.note.strip(),
             ctx.user_id, ts, ts),
        )
        _set_items(c, rx_id, res["id"], body.items)
        audit.log(c, ctx, "rx.create", "rx", rx_id, number)
        return _detail(c, ctx, _load(c, ctx, rx_id))


@router.get("/{rx_id}")
def get_rx(rx_id: str, ctx: Ctx = Depends(auth)):
    with ro() as c:
        return _detail(c, ctx, _load(c, ctx, rx_id))


@router.patch("/{rx_id}")
def update_rx(rx_id: str, body: RxPatch, ctx: Ctx = Depends(auth)):
    need_type(ctx, "facility")
    data = body.model_dump(exclude_unset=True)
    with tx() as c:
        r = _load(c, ctx, rx_id)
        if r["status"] != "draft":
            raise HTTPException(409, "Nur Entwürfe lassen sich ändern.")
        if "pharmacy_id" in data:
            if data["pharmacy_id"]:
                need_partner(c, ctx.org_id, data["pharmacy_id"], "pharmacy")
            c.execute("UPDATE rx_requests SET pharmacy_id = ? WHERE id = ?", (data["pharmacy_id"] or None, rx_id))
        if data.get("note") is not None:
            c.execute("UPDATE rx_requests SET note = ? WHERE id = ?", (data["note"].strip(), rx_id))
        if body.items is not None:
            _set_items(c, rx_id, r["resident_id"], body.items)
        c.execute("UPDATE rx_requests SET updated_at = ? WHERE id = ?", (now(), rx_id))
        return _detail(c, ctx, _load(c, ctx, rx_id))


@router.post("/{rx_id}/release")
def release_rx(rx_id: str, ctx: Ctx = Depends(auth)):
    """Freigabe durch die Pflegefachkraft – erst jetzt sieht die Praxis die Anforderung."""
    need_pfk(ctx)
    with tx() as c:
        r = _load(c, ctx, rx_id)
        if r["status"] != "draft":
            raise HTTPException(409, "Diese Anforderung ist bereits freigegeben oder abgeschlossen.")
        _resync_items(c, rx_id)
        detail = _detail(c, ctx, r)
        missing = [chk["label"].replace(" angegeben", "").replace(" dokumentiert", "")
                   for chk in detail["checks"] if chk["level"] == "required" and not chk["ok"]]
        if missing:
            raise HTTPException(409, "Noch unvollständig – es fehlt: " + "; ".join(missing) + ".")
        ts = now()
        c.execute("UPDATE rx_requests SET status = 'requested', released_by = ?, released_at = ?, updated_at = ? "
                  "WHERE id = ?", (ctx.user_id, ts, ts, rx_id))
        audit.log(c, ctx, "rx.release", "rx", rx_id, r["number"], orgs=[r["practice_id"]])
        return _detail(c, ctx, _load(c, ctx, rx_id))


@router.post("/{rx_id}/cancel")
def cancel_rx(rx_id: str, body: ReasonIn, ctx: Ctx = Depends(auth)):
    need_type(ctx, "facility")
    with tx() as c:
        r = _load(c, ctx, rx_id)
        revoked = _revoked(c, r)
        if "cancel" not in _actions(ctx, r, revoked):
            if ctx.role not in PFK_ROLES and (r["status"] == "requested" or (revoked and r["status"] not in FINAL)):
                raise HTTPException(403, "Eine freigegebene Anforderung zieht nur eine Pflegefachkraft zurück.")
            raise HTTPException(409, "Zurückziehen ist nur möglich, solange die Praxis nicht entschieden hat.")
        c.execute("UPDATE rx_requests SET status = 'cancelled', cancel_reason = ?, updated_at = ? WHERE id = ?",
                  (body.reason.strip(), now(), rx_id))
        audit.log(c, ctx, "rx.cancel", "rx", rx_id, r["number"], orgs=_participants(r))
        return _detail(c, ctx, _load(c, ctx, rx_id))


@router.post("/{rx_id}/decide")
def decide_rx(rx_id: str, body: DecideIn, ctx: Ctx = Depends(auth)):
    """Die Ärzt*in hält fest, was verordnet und was abgelehnt wurde."""
    need_type(ctx, "practice")
    need_role(ctx, "arzt")
    if _TOKEN_LIKE.search(body.reference):
        raise HTTPException(422, "Bitte keine E-Rezept-Token eintragen. Token gehören ausschließlich in die Telematikinfrastruktur.")
    with tx() as c:
        r = _load(c, ctx, rx_id)
        _need_consent(c, ctx, r)
        if r["status"] != "requested":
            raise HTTPException(409, "Über diese Anforderung wurde bereits entschieden.")
        items = {i["id"]: i for i in _items(c, rx_id)}
        decisions = {d.id: d for d in body.items}
        if set(decisions) != set(items):
            raise HTTPException(422, "Bitte für jedes Medikament eine Entscheidung treffen.")
        for item_id, decision in decisions.items():
            if decision.decision == "rejected" and len(decision.note.strip()) < 3:
                raise HTTPException(422, f"Bitte die Ablehnung von „{items[item_id]['name']}“ kurz begründen.")
            c.execute("UPDATE rx_items SET practice_status = ?, practice_note = ? WHERE id = ?",
                      (decision.decision, decision.note.strip(), item_id))
        issued = sum(1 for d in decisions.values() if d.decision == "issued")
        ts = now()
        if issued == 0:
            c.execute("UPDATE rx_requests SET status = 'rejected', decided_by = ?, decided_at = ?, updated_at = ? "
                      "WHERE id = ?", (ctx.user_id, ts, ts, rx_id))
            audit.log(c, ctx, "rx.reject", "rx", rx_id, r["number"], orgs=[r["facility_id"]])
        else:
            c.execute("UPDATE rx_requests SET status = 'issued', decided_by = ?, decided_at = ?, rx_reference = ?, "
                      "updated_at = ? WHERE id = ?", (ctx.user_id, ts, body.reference.strip(), ts, rx_id))
            audit.log(c, ctx, "rx.issue", "rx", rx_id, f"{r['number']}, {issued} von {len(items)} verordnet",
                      orgs=[r["facility_id"]])
            # BtM-Rezepte und Verordnungen auf Muster 16 (etwa apothekenpflichtige Medizinprodukte) gibt es
            # nur auf Papier: Das Original muss körperlich in die Apotheke. Solche Vorgänge laufen deshalb
            # nie automatisch als „direkt übermittelt“.
            paper = any(items[item_id]["btm"] or items[item_id]["paper_rx"]
                        for item_id, d in decisions.items() if d.decision == "issued")
            if r["pharmacy_id"] and not paper and _direct_allowed(c, r):
                c.execute("UPDATE rx_requests SET status = 'at_pharmacy', route = 'direct', forwarded_at = ? WHERE id = ?",
                          (ts, rx_id))
                audit.log(c, None, "rx.route_direct", "rx", rx_id, r["number"],
                          orgs=[r["facility_id"], r["practice_id"], r["pharmacy_id"]])
        return _detail(c, ctx, _load(c, ctx, rx_id))


@router.post("/{rx_id}/forward")
def forward_rx(rx_id: str, body: ForwardIn, ctx: Ctx = Depends(auth)):
    """Die Einrichtung gibt die Verordnung an die Apotheke weiter (klassischer Weg)."""
    need_pfk(ctx)
    with tx() as c:
        r = _load(c, ctx, rx_id)
        if r["status"] != "issued":
            raise HTTPException(409, "Weitergeben ist erst möglich, wenn die Praxis verordnet hat.")
        pharmacy_id = body.pharmacy_id or r["pharmacy_id"]
        if not pharmacy_id:
            raise HTTPException(422, "Bitte eine Apotheke wählen.")
        need_partner(c, ctx.org_id, pharmacy_id, "pharmacy")
        if not has_consent(c, r["resident_id"], pharmacy_id):
            raise HTTPException(409, "Für diese Apotheke ist keine Einwilligung dokumentiert (freie Apothekenwahl).")
        ts = now()
        c.execute("UPDATE rx_requests SET status = 'at_pharmacy', route = 'via_facility', pharmacy_id = ?, "
                  "forwarded_at = ?, updated_at = ? WHERE id = ?", (pharmacy_id, ts, ts, rx_id))
        audit.log(c, ctx, "rx.forward", "rx", rx_id, r["number"], orgs=[r["practice_id"], pharmacy_id])
        return _detail(c, ctx, _load(c, ctx, rx_id))


@router.post("/{rx_id}/pharmacy")
def pharmacy_step(rx_id: str, body: PharmacyIn, ctx: Ctx = Depends(auth)):
    """Apotheke: annehmen, Verfügbarkeit eintragen, bereitstellen, ausliefern."""
    need_type(ctx, "pharmacy")
    allowed = {
        "update": ("at_pharmacy", "in_progress", "ready"),
        "accept": ("at_pharmacy",),
        "ready": ("at_pharmacy", "in_progress"),
        "deliver": ("ready",),
    }
    with tx() as c:
        r = _load(c, ctx, rx_id)
        _need_consent(c, ctx, r)
        if r["status"] not in allowed[body.step]:
            raise HTTPException(409, "Dieser Schritt passt nicht zum aktuellen Stand der Bestellung.")
        issued = {i["id"]: i for i in _items(c, rx_id) if i["practice_status"] == "issued"}
        for item in body.items:
            if item.id not in issued:
                raise HTTPException(422, "Unbekannte Position.")
            if item.status == "unavailable" and len(item.note.strip()) < 3:
                raise HTTPException(422, f"Bitte kurz angeben, warum „{issued[item.id]['name']}“ nicht lieferbar ist.")
            c.execute("UPDATE rx_items SET pharmacy_status = ?, pharmacy_note = ? WHERE id = ?",
                      (item.status, item.note.strip(), item.id))
        ts = now()
        if body.planned_delivery is not None:
            c.execute("UPDATE rx_requests SET planned_delivery = ? WHERE id = ?",
                      (body.planned_delivery.isoformat(), rx_id))
        orgs = [r["facility_id"], r["practice_id"]]
        if body.step == "accept":
            c.execute("UPDATE rx_requests SET status = 'in_progress', updated_at = ? WHERE id = ?", (ts, rx_id))
            audit.log(c, ctx, "rx.pharmacy_accept", "rx", rx_id, r["number"], orgs=orgs)
        elif body.step == "ready":
            current = [i for i in _items(c, rx_id) if i["practice_status"] == "issued"]
            if any(i["pharmacy_status"] == "open" for i in current):
                raise HTTPException(409, "Bitte für jede Position angeben, ob sie lieferbar ist.")
            if not any(i["pharmacy_status"] == "available" for i in current):
                raise HTTPException(409, "Keine Position ist lieferbar – bitte per Rückfrage klären statt bereitzustellen.")
            c.execute("UPDATE rx_requests SET status = 'ready', updated_at = ? WHERE id = ?", (ts, rx_id))
            audit.log(c, ctx, "rx.pharmacy_ready", "rx", rx_id, r["number"], orgs=orgs)
        elif body.step == "deliver":
            c.execute("UPDATE rx_requests SET status = 'delivered', delivered_at = ?, updated_at = ? WHERE id = ?",
                      (ts, ts, rx_id))
            audit.log(c, ctx, "rx.pharmacy_deliver", "rx", rx_id, r["number"], orgs=orgs)
        else:
            back = ""
            if r["status"] == "ready":
                # „Bereit“ gilt nur, solange jede Position entschieden und mindestens eine lieferbar ist.
                current = [i for i in _items(c, rx_id) if i["practice_status"] == "issued"]
                if any(i["pharmacy_status"] == "open" for i in current) or not any(
                        i["pharmacy_status"] == "available" for i in current):
                    back = ", status = 'in_progress'"
            c.execute(f"UPDATE rx_requests SET updated_at = ?{back} WHERE id = ?", (ts, rx_id))
            audit.log(c, ctx, "rx.pharmacy_update", "rx", rx_id,
                      r["number"] + (", zurück in Bearbeitung" if back else ""), orgs=orgs)
        return _detail(c, ctx, _load(c, ctx, rx_id))


@router.post("/{rx_id}/receive")
def receive_rx(rx_id: str, body: ReceiveIn, ctx: Ctx = Depends(auth)):
    """Wareneingang: Die Pflegefachkraft bestätigt die Lieferung, der Vorrat wird fortgeschrieben."""
    need_pfk(ctx)
    with tx() as c:
        r = _load(c, ctx, rx_id)
        if r["status"] not in ("delivered", "issued"):
            raise HTTPException(409, "Für diesen Stand gibt es keinen Wareneingang.")
        given = {i.id: i.packs for i in body.items}
        issued_ids = {i["id"] for i in _items(c, rx_id) if i["practice_status"] == "issued"}
        if set(given) - issued_ids:
            raise HTTPException(422, "Eine Position gehört nicht zu den verordneten Medikamenten dieser Anforderung.")
        booked = 0
        for item in _items(c, rx_id):
            if item["practice_status"] != "issued":
                continue
            default = item["packs"] if item["pharmacy_status"] != "unavailable" else 0
            packs = given.get(item["id"], default)
            c.execute("UPDATE rx_items SET received_packs = ? WHERE id = ?", (packs, item["id"]))
            if packs > 0 and item["medication_id"] and item["pack_size"]:
                med = dict(c.execute("SELECT * FROM medications WHERE id = ?", (item["medication_id"],)).fetchone())
                rest = meds.remaining(med, today()) or 0.0
                c.execute("UPDATE medications SET stock = ?, stock_date = ?, updated_at = ? WHERE id = ?",
                          (rest + packs * item["pack_size"], today().isoformat(), now(), med["id"]))
                booked += 1
        ts = now()
        # Abschluss direkt aus „verordnet“: Die Ware kam nicht über die Apotheke in Stafette
        # (z. B. BtM-Rezept persönlich eingelöst). Das soll im Verlauf erkennbar bleiben.
        route = r["route"] or ("pickup" if r["status"] == "issued" else None)
        c.execute("UPDATE rx_requests SET status = 'completed', route = ?, received_by = ?, received_at = ?, updated_at = ? "
                  "WHERE id = ?", (route, ctx.user_id, ts, ts, rx_id))
        if route == "pickup":
            audit.log(c, ctx, "rx.pickup", "rx", rx_id, f"{r['number']}, ohne Apotheke in Stafette abgeschlossen",
                      orgs=_participants(r))
        audit.log(c, ctx, "rx.receive", "rx", rx_id, f"{r['number']}, {booked} Position(en) eingebucht",
                  orgs=_participants(r))
        return _detail(c, ctx, _load(c, ctx, rx_id))


@router.post("/{rx_id}/messages")
def post_message(rx_id: str, body: MessageIn, ctx: Ctx = Depends(auth)):
    with tx() as c:
        r = _load(c, ctx, rx_id)
        if r["status"] in FINAL or r["status"] == "draft":
            raise HTTPException(409, "Zu diesem Vorgang sind keine Rückfragen mehr möglich.")
        _need_consent(c, ctx, r)
        if body.to_org in _revoked(c, r):
            raise HTTPException(409, "Für diese Organisation ist die Einwilligung widerrufen.")
        if body.to_org not in _participants(r):
            raise HTTPException(422, "Diese Organisation ist an dem Vorgang nicht beteiligt.")
        messages.post(c, ctx, "rx", rx_id, body.to_org, body.text, body.needs_reply, body.attachment_ids)
        c.execute("UPDATE rx_requests SET updated_at = ? WHERE id = ?", (now(), rx_id))
        audit.log(c, ctx, "rx.message", "rx", rx_id, r["number"] + messages.attachment_note(body.attachment_ids),
                  orgs=[body.to_org])
        return _detail(c, ctx, _load(c, ctx, rx_id))
