"""Bewohner*innen, Einwilligungen und Medikationsplan (Vorrat und Reichweite)."""
from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import audit
from ..access import facility_resident, has_consent, need_partner, org_brief, user_names
from ..config import settings
from ..db import many, new_id, now, ro, today, tx
from ..security import Ctx, auth, need_pfk, need_type
from ..services import meds

router = APIRouter(prefix="/api")


# ------------------------------------------------------------ Bewohner*innen

class ResidentIn(BaseModel):
    first_name: str = Field(min_length=1, max_length=80)
    last_name: str = Field(min_length=1, max_length=80)
    birth_date: dt.date
    ward: str = Field("", max_length=40)
    room: str = Field("", max_length=20)
    care_level: int | None = Field(None, ge=1, le=5)
    insurance_name: str = Field("", max_length=80)
    insurance_no: str = Field("", max_length=20)
    legal_rep: str = Field("", max_length=160)
    practice_id: str | None = None
    pharmacy_id: str | None = None


class ResidentPatch(BaseModel):
    first_name: str | None = Field(None, min_length=1, max_length=80)
    last_name: str | None = Field(None, min_length=1, max_length=80)
    birth_date: dt.date | None = None
    ward: str | None = Field(None, max_length=40)
    room: str | None = Field(None, max_length=20)
    care_level: int | None = Field(None, ge=1, le=5)
    insurance_name: str | None = Field(None, max_length=80)
    insurance_no: str | None = Field(None, max_length=20)
    legal_rep: str | None = Field(None, max_length=160)
    practice_id: str | None = None
    pharmacy_id: str | None = None
    active: bool | None = None


def _check_birth(value: dt.date) -> None:
    if value > today() or value.year < 1900:
        raise HTTPException(422, "Das Geburtsdatum ist nicht plausibel.")


def open_med_ids(c, facility_id: str) -> set[str]:
    """Medikamente, für die bereits eine Anforderung unterwegs ist."""
    marks = ",".join("?" * len(meds.OPEN_RX_STATES))
    return {r["medication_id"] for r in c.execute(
        f"SELECT i.medication_id FROM rx_items i JOIN rx_requests r ON r.id = i.request_id "
        f"WHERE r.facility_id = ? AND r.status IN ({marks}) AND i.practice_status <> 'rejected' "
        f"AND i.medication_id IS NOT NULL", (facility_id, *meds.OPEN_RX_STATES),
    )}


@router.get("/residents")
def list_residents(include_inactive: bool = False, ctx: Ctx = Depends(auth)):
    with ro() as c:
        if ctx.org_type != "facility":
            # Praxis/Apotheke: nur Personen mit gültiger Einwilligung, nur der knappe Datensatz.
            return many(c.execute(
                "SELECT r.id, r.first_name, r.last_name, r.birth_date, r.ward, r.room, r.insurance_name, "
                "r.insurance_no, r.facility_id, o.name AS facility_name "
                "FROM consents k JOIN residents r ON r.id = k.resident_id "
                "JOIN orgs o ON o.id = r.facility_id "
                "JOIN partnerships p ON p.facility_id = r.facility_id AND p.partner_id = k.org_id "
                "WHERE k.org_id = ? AND k.revoked_at IS NULL AND r.active = 1 "
                "ORDER BY r.last_name, r.first_name", (ctx.org_id,),
            ))

        where = "" if include_inactive else " AND active = 1"
        rows = many(c.execute(
            f"SELECT * FROM residents WHERE facility_id = ?{where} ORDER BY active DESC, last_name, first_name",
            (ctx.org_id,),
        ))
        sis_by = {}
        for s in c.execute("SELECT resident_id, status, version FROM sis WHERE facility_id = ? ORDER BY version",
                           (ctx.org_id,)):
            sis_by[s["resident_id"]] = {"status": s["status"], "version": s["version"]}
        open_ids = open_med_ids(c, ctx.org_id)
        low_by: dict[str, int] = {}
        for m in c.execute(
            "SELECT m.* FROM medications m JOIN residents r ON r.id = m.resident_id "
            "WHERE r.facility_id = ? AND m.active = 1", (ctx.org_id,),
        ):
            m = dict(m)
            if meds.level(m, today(), settings.low_stock_days) in ("low", "critical") and m["id"] not in open_ids:
                low_by[m["resident_id"]] = low_by.get(m["resident_id"], 0) + 1
        marks = ",".join("?" * len(meds.OPEN_RX_STATES))
        rx_by = {r["resident_id"]: r["n"] for r in c.execute(
            f"SELECT resident_id, COUNT(*) AS n FROM rx_requests WHERE facility_id = ? AND status IN ({marks}) "
            f"GROUP BY resident_id", (ctx.org_id, *meds.OPEN_RX_STATES),
        )}
        consent_by: dict[str, list[str]] = {}
        for k in c.execute(
            "SELECT k.resident_id, k.org_id FROM consents k JOIN residents r ON r.id = k.resident_id "
            "WHERE r.facility_id = ? AND k.revoked_at IS NULL", (ctx.org_id,),
        ):
            consent_by.setdefault(k["resident_id"], []).append(k["org_id"])
        for row in rows:
            row["sis"] = sis_by.get(row["id"])
            row["low_meds"] = low_by.get(row["id"], 0)
            row["open_rx"] = rx_by.get(row["id"], 0)
            row["consent_orgs"] = consent_by.get(row["id"], [])
        return rows


@router.post("/residents")
def create_resident(body: ResidentIn, ctx: Ctx = Depends(auth)):
    need_pfk(ctx)
    _check_birth(body.birth_date)
    with tx() as c:
        if body.practice_id:
            need_partner(c, ctx.org_id, body.practice_id, "practice")
        if body.pharmacy_id:
            need_partner(c, ctx.org_id, body.pharmacy_id, "pharmacy")
        rid, ts = new_id(), now()
        c.execute(
            "INSERT INTO residents(id, facility_id, first_name, last_name, birth_date, ward, room, care_level, "
            "insurance_name, insurance_no, legal_rep, practice_id, pharmacy_id, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (rid, ctx.org_id, body.first_name.strip(), body.last_name.strip(), body.birth_date.isoformat(),
             body.ward.strip(), body.room.strip(), body.care_level, body.insurance_name.strip(),
             body.insurance_no.strip(), body.legal_rep.strip(), body.practice_id or None,
             body.pharmacy_id or None, ts, ts),
        )
        audit.log(c, ctx, "resident.create", "resident", rid)
    return get_resident(rid, ctx)


@router.get("/residents/{resident_id}")
def get_resident(resident_id: str, ctx: Ctx = Depends(auth)):
    with ro() as c:
        if ctx.org_type != "facility":
            row = c.execute(
                "SELECT r.id, r.first_name, r.last_name, r.birth_date, r.ward, r.room, r.insurance_name, "
                "r.insurance_no, r.facility_id FROM residents r "
                "JOIN partnerships p ON p.facility_id = r.facility_id AND p.partner_id = ? "
                "WHERE r.id = ? AND r.active = 1", (ctx.org_id, resident_id),
            ).fetchone()
            if row is None or not has_consent(c, resident_id, ctx.org_id):
                raise HTTPException(404, "Bewohner*in nicht gefunden.")
            out = dict(row)
            out["facility"] = org_brief(c, row["facility_id"])
            return out

        res = facility_resident(c, ctx, resident_id)
        consents = many(c.execute(
            "SELECT k.*, o.name AS org_name, o.type AS org_type FROM consents k JOIN orgs o ON o.id = k.org_id "
            "WHERE k.resident_id = ? ORDER BY k.revoked_at IS NOT NULL, k.recorded_at DESC", (resident_id,),
        ))
        names = user_names(c, *[k["recorded_by"] for k in consents], *[k["revoked_by"] for k in consents])
        for k in consents:
            k["recorded_by_name"] = names.get(k["recorded_by"], "")
            k["revoked_by_name"] = names.get(k["revoked_by"] or "", "")
        res["consents"] = consents
        res["practice"] = org_brief(c, res["practice_id"])
        res["pharmacy"] = org_brief(c, res["pharmacy_id"])
        return res


@router.patch("/residents/{resident_id}")
def update_resident(resident_id: str, body: ResidentPatch, ctx: Ctx = Depends(auth)):
    need_pfk(ctx)
    data = body.model_dump(exclude_unset=True)
    with tx() as c:
        facility_resident(c, ctx, resident_id)
        if data.get("birth_date"):
            _check_birth(data["birth_date"])
            data["birth_date"] = data["birth_date"].isoformat()
        if data.get("practice_id"):
            need_partner(c, ctx.org_id, data["practice_id"], "practice")
        if data.get("pharmacy_id"):
            need_partner(c, ctx.org_id, data["pharmacy_id"], "pharmacy")
        sets, params = [], []
        for key, value in data.items():
            if key in ("practice_id", "pharmacy_id"):
                value = value or None
            elif key == "active":
                if value is None:
                    continue
                value = int(value)
            elif key == "care_level":
                pass
            elif value is None:
                continue
            elif isinstance(value, str):
                value = value.strip()
            sets.append(f"{key} = ?")
            params.append(value)
        if sets:
            c.execute(f"UPDATE residents SET {', '.join(sets)}, updated_at = ? WHERE id = ?",
                      (*params, now(), resident_id))
            audit.log(c, ctx, "resident.update", "resident", resident_id)
    return get_resident(resident_id, ctx)


# -------------------------------------------------------------- Einwilligungen

class ConsentIn(BaseModel):
    org_id: str
    granted_on: dt.date
    granted_by: str = Field(min_length=2, max_length=160)


@router.post("/residents/{resident_id}/consents")
def add_consent(resident_id: str, body: ConsentIn, ctx: Ctx = Depends(auth)):
    """Dokumentiert die Einwilligung in den Datenaustausch mit einer Praxis oder Apotheke."""
    need_pfk(ctx)
    if body.granted_on > today():
        raise HTTPException(422, "Das Datum der Einwilligung liegt in der Zukunft.")
    with tx() as c:
        facility_resident(c, ctx, resident_id)
        link = c.execute(
            "SELECT o.name FROM partnerships p JOIN orgs o ON o.id = p.partner_id "
            "WHERE p.facility_id = ? AND p.partner_id = ?", (ctx.org_id, body.org_id),
        ).fetchone()
        if link is None:
            raise HTTPException(422, "Diese Organisation ist nicht mit der Einrichtung verknüpft.")
        if has_consent(c, resident_id, body.org_id):
            raise HTTPException(409, "Für diese Organisation ist bereits eine Einwilligung dokumentiert.")
        cid = new_id()
        c.execute(
            "INSERT INTO consents(id, resident_id, org_id, granted_on, granted_by, recorded_by, recorded_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (cid, resident_id, body.org_id, body.granted_on.isoformat(), body.granted_by.strip(), ctx.user_id, now()),
        )
        audit.log(c, ctx, "consent.grant", "resident", resident_id, link["name"])
    return get_resident(resident_id, ctx)


@router.post("/consents/{consent_id}/revoke")
def revoke_consent(consent_id: str, ctx: Ctx = Depends(auth)):
    need_pfk(ctx)
    with tx() as c:
        row = c.execute(
            "SELECT k.*, o.name AS org_name FROM consents k JOIN residents r ON r.id = k.resident_id "
            "JOIN orgs o ON o.id = k.org_id WHERE k.id = ? AND r.facility_id = ?", (consent_id, ctx.org_id),
        ).fetchone()
        if row is None:
            raise HTTPException(404, "Einwilligung nicht gefunden.")
        if row["revoked_at"]:
            raise HTTPException(409, "Diese Einwilligung ist bereits widerrufen.")
        c.execute("UPDATE consents SET revoked_at = ?, revoked_by = ? WHERE id = ?", (now(), ctx.user_id, consent_id))
        audit.log(c, ctx, "consent.revoke", "resident", row["resident_id"], row["org_name"])
        resident_id = row["resident_id"]
    return get_resident(resident_id, ctx)


# ------------------------------------------------------------ Medikationsplan

class MedIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    substance: str = Field("", max_length=120)
    strength: str = Field("", max_length=40)
    form: str = Field("", max_length=60)
    pzn: str = Field("", max_length=12)
    dose_morning: float = Field(0, ge=0, le=50)
    dose_noon: float = Field(0, ge=0, le=50)
    dose_evening: float = Field(0, ge=0, le=50)
    dose_night: float = Field(0, ge=0, le=50)
    prn: bool = False
    prn_note: str = Field("", max_length=200)
    unit: str = Field("Stück", max_length=20)
    pack_size: float | None = Field(None, gt=0, le=10000)
    pack_norm: str = Field("", max_length=4)
    stock: float | None = Field(None, ge=0, le=100000)
    prescriber_id: str | None = None
    btm: bool = False
    paper_rx: bool = False
    note: str = Field("", max_length=300)


class MedPatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    substance: str | None = Field(None, max_length=120)
    strength: str | None = Field(None, max_length=40)
    form: str | None = Field(None, max_length=60)
    pzn: str | None = Field(None, max_length=12)
    dose_morning: float | None = Field(None, ge=0, le=50)
    dose_noon: float | None = Field(None, ge=0, le=50)
    dose_evening: float | None = Field(None, ge=0, le=50)
    dose_night: float | None = Field(None, ge=0, le=50)
    prn: bool | None = None
    prn_note: str | None = Field(None, max_length=200)
    unit: str | None = Field(None, max_length=20)
    pack_size: float | None = Field(None, gt=0, le=10000)
    pack_norm: str | None = Field(None, max_length=4)
    stock: float | None = Field(None, ge=0, le=100000)
    prescriber_id: str | None = None
    btm: bool | None = None
    paper_rx: bool | None = None
    note: str | None = Field(None, max_length=300)
    active: bool | None = None


class StockIn(BaseModel):
    stock: float = Field(ge=0, le=100000)


def _med_or_404(c, ctx: Ctx, med_id: str) -> dict:
    if ctx.org_type != "facility":
        raise HTTPException(403, "Nur für Pflegeeinrichtungen.")
    row = c.execute(
        "SELECT m.* FROM medications m JOIN residents r ON r.id = m.resident_id "
        "WHERE m.id = ? AND r.facility_id = ?", (med_id, ctx.org_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Medikament nicht gefunden.")
    return dict(row)


def _med_views(c, ctx: Ctx, resident_id: str) -> list[dict]:
    open_ids = open_med_ids(c, ctx.org_id)
    rows = many(c.execute(
        "SELECT m.*, o.name AS prescriber_name FROM medications m LEFT JOIN orgs o ON o.id = m.prescriber_id "
        "WHERE m.resident_id = ? ORDER BY m.active DESC, m.prn, m.name", (resident_id,),
    ))
    return [meds.view(m, today(), settings.low_stock_days, open_ids) for m in rows]


@router.get("/residents/{resident_id}/medications")
def list_medications(resident_id: str, ctx: Ctx = Depends(auth)):
    with ro() as c:
        facility_resident(c, ctx, resident_id)
        return _med_views(c, ctx, resident_id)


@router.post("/residents/{resident_id}/medications")
def create_medication(resident_id: str, body: MedIn, ctx: Ctx = Depends(auth)):
    need_pfk(ctx)
    with tx() as c:
        facility_resident(c, ctx, resident_id)
        if body.prescriber_id:
            need_partner(c, ctx.org_id, body.prescriber_id, "practice")
        mid, ts = new_id(), now()
        c.execute(
            "INSERT INTO medications(id, resident_id, name, substance, strength, form, pzn, dose_morning, dose_noon, "
            "dose_evening, dose_night, prn, prn_note, unit, pack_size, pack_norm, stock, stock_date, prescriber_id, "
            "btm, paper_rx, note, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (mid, resident_id, body.name.strip(), body.substance.strip(), body.strength.strip(), body.form.strip(),
             body.pzn.strip(), body.dose_morning, body.dose_noon, body.dose_evening, body.dose_night,
             int(body.prn), body.prn_note.strip(), body.unit.strip() or "Stück", body.pack_size,
             body.pack_norm.strip(), body.stock, today().isoformat() if body.stock is not None else None,
             body.prescriber_id or None, int(body.btm), int(body.paper_rx), body.note.strip(), ts, ts),
        )
        audit.log(c, ctx, "med.create", "resident", resident_id, body.name.strip())
        return _med_views(c, ctx, resident_id)


@router.patch("/medications/{med_id}")
def update_medication(med_id: str, body: MedPatch, ctx: Ctx = Depends(auth)):
    need_pfk(ctx)
    data = body.model_dump(exclude_unset=True)
    with tx() as c:
        med = _med_or_404(c, ctx, med_id)
        if data.get("prescriber_id"):
            need_partner(c, ctx.org_id, data["prescriber_id"], "practice")
        sets, params = [], []
        for key, value in data.items():
            if key in ("prn", "btm", "paper_rx", "active"):
                if value is None:
                    continue
                value = int(value)
            elif key == "prescriber_id":
                value = value or None
            elif key in ("pack_size", "stock"):
                pass
            elif value is None:
                continue
            elif isinstance(value, str):
                value = value.strip()
            sets.append(f"{key} = ?")
            params.append(value)
        if "stock" in data:
            sets.append("stock_date = ?")
            params.append(today().isoformat() if data["stock"] is not None else None)
        if sets:
            c.execute(f"UPDATE medications SET {', '.join(sets)}, updated_at = ? WHERE id = ?",
                      (*params, now(), med_id))
            audit.log(c, ctx, "med.update", "resident", med["resident_id"], med["name"])
        return _med_views(c, ctx, med["resident_id"])


@router.post("/medications/{med_id}/stock")
def count_stock(med_id: str, body: StockIn, ctx: Ctx = Depends(auth)):
    """Bestand gezählt: Ab heute rechnet die Reichweite von diesem Wert aus."""
    need_pfk(ctx)
    with tx() as c:
        med = _med_or_404(c, ctx, med_id)
        c.execute("UPDATE medications SET stock = ?, stock_date = ?, updated_at = ? WHERE id = ?",
                  (body.stock, today().isoformat(), now(), med_id))
        audit.log(c, ctx, "med.stock", "resident", med["resident_id"], med["name"])
        return _med_views(c, ctx, med["resident_id"])


@router.get("/medications/low")
def low_medications(ctx: Ctx = Depends(auth)):
    """Alle knappen Medikamente der Einrichtung, die noch nicht angefordert sind."""
    need_type(ctx, "facility")
    with ro() as c:
        open_ids = open_med_ids(c, ctx.org_id)
        rows = many(c.execute(
            "SELECT m.*, r.first_name, r.last_name, r.room, o.name AS prescriber_name "
            "FROM medications m JOIN residents r ON r.id = m.resident_id "
            "LEFT JOIN orgs o ON o.id = m.prescriber_id "
            "WHERE r.facility_id = ? AND r.active = 1 AND m.active = 1", (ctx.org_id,),
        ))
        out = [meds.view(m, today(), settings.low_stock_days, open_ids) for m in rows]
        out = [m for m in out if m["level"] in ("low", "critical")]
        out.sort(key=lambda m: (m["days_left"] if m["days_left"] is not None else 999, m["last_name"]))
        return out
