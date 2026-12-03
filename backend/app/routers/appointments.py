"""Termine zwischen Einrichtung und Praxis bzw. Apotheke.

Zustände:
  requested → proposed → confirmed → done
  Nebenwege: declined, cancelled. Nach „done“ kann die Praxis eine Rückmeldung
  hinterlassen, die eine Pflegefachkraft quittiert.

``awaiting_org`` sagt jederzeit, wer am Zug ist – daraus entstehen die Aufgaben.
Zeiten werden als Ortszeit gespeichert (alle Beteiligten sitzen in derselben Zeitzone).
"""
from __future__ import annotations

import datetime as dt
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import audit, messages
from ..access import facility_resident, has_consent, org_brief, partnership, resident_brief, user_names
from ..db import many, new_id, next_number, now, ro, tx
from ..security import PFK_ROLES, Ctx, auth, need_pfk

router = APIRouter(prefix="/api/appointments")

KINDS: dict[str, tuple[str, ...]] = {
    "practice": ("home_visit", "practice_visit", "video", "phone", "lab", "other"),
    "pharmacy": ("delivery", "inspection", "consult", "other"),
}
ACTIVE = ("requested", "proposed", "confirmed")
CLOSED = ("declined", "cancelled")


class ApptIn(BaseModel):
    partner_id: str | None = None    # setzt die Einrichtung
    facility_id: str | None = None   # setzt Praxis oder Apotheke
    resident_id: str | None = None
    kind: str
    reason: str = Field(min_length=3, max_length=600)
    urgency: Literal["routine", "soon", "urgent"] = "routine"
    preferred: str = Field("", max_length=300)
    start_at: str | None = None
    duration_min: int = Field(15, ge=5, le=480)
    location: str = Field("", max_length=160)
    transport: Literal["none", "taxi", "wheelchair", "lying"] = "none"
    escort: bool = False
    transport_note: str = Field("", max_length=300)


class ProposeIn(BaseModel):
    start_at: str
    duration_min: int = Field(15, ge=5, le=480)
    location: str = Field("", max_length=160)


class ReasonIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class CompleteIn(BaseModel):
    feedback: str = Field("", max_length=2000)


class FeedbackIn(BaseModel):
    feedback: str = Field(min_length=3, max_length=2000)


class MessageIn(BaseModel):
    text: str = Field("", max_length=2000)
    needs_reply: bool = False
    attachment_ids: list[str] = Field(default_factory=list, max_length=3)


# ------------------------------------------------------------------- Helfer

def _parse_start(value: str, must_be_future: bool = True) -> str:
    try:
        parsed = dt.datetime.strptime(value[:16], "%Y-%m-%dT%H:%M")
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, "Bitte Datum und Uhrzeit angeben.") from exc
    if must_be_future and parsed < dt.datetime.now() - dt.timedelta(minutes=5):
        raise HTTPException(422, "Der Termin liegt in der Vergangenheit.")
    return parsed.strftime("%Y-%m-%dT%H:%M")


def _load(c, ctx: Ctx, appt_id: str) -> dict[str, Any]:
    row = c.execute("SELECT * FROM appointments WHERE id = ?", (appt_id,)).fetchone()
    if row is None or ctx.org_id not in (row["facility_id"], row["partner_id"]):
        raise HTTPException(404, "Termin nicht gefunden.")
    return dict(row)


def _other(ctx: Ctx, a: dict[str, Any]) -> str:
    return a["partner_id"] if ctx.org_id == a["facility_id"] else a["facility_id"]


def _revoked(c, a: dict[str, Any]) -> bool:
    """Termin mit Bewohner*in, aber die Einwilligung für den Partner fehlt inzwischen."""
    return bool(a["resident_id"]) and not has_consent(c, a["resident_id"], a["partner_id"])


def _actions(c, ctx: Ctx, a: dict[str, Any]) -> list[str]:
    status, my_turn, out = a["status"], a["awaiting_org"] == ctx.org_id, []
    revoked = _revoked(c, a)
    if revoked and ctx.org_type != "facility":
        return []  # ohne Einwilligung nur noch zur Ansicht
    if revoked:
        # Die Einrichtung kann den Termin nur noch beenden.
        if status in ("requested", "proposed", "confirmed") and ctx.role in PFK_ROLES:
            return ["cancel"]
        if status == "done" and a["feedback"] and not a["ack_at"] and ctx.role in PFK_ROLES:
            return ["ack"]
        return []
    if status in ("requested", "proposed"):
        if my_turn:
            out.append("propose")
            if status == "proposed":
                out.append("confirm")
            out.append("decline")
        else:
            out.append("cancel")
    elif status == "confirmed":
        started = bool(a["start_at"]) and a["start_at"] <= dt.datetime.now().strftime("%Y-%m-%dT%H:%M")
        out += (["complete"] if started else []) + ["propose", "cancel"]
    elif status == "done":
        if ctx.org_id == a["partner_id"] and not a["feedback"]:
            out.append("feedback")
        if ctx.org_id == a["facility_id"] and a["feedback"] and not a["ack_at"] and ctx.role in PFK_ROLES:
            out.append("ack")
    if status not in CLOSED:
        out.append("message")
    if ctx.org_type == "facility" and ctx.role not in PFK_ROLES:
        # Absagen, Ablehnen und Verschieben eines bestätigten Termins verzögert oder beendet eine
        # ärztliche Versorgung: Das entscheidet die Pflegefachkraft (§ 4 PflBG).
        # Ausnahme: die eigene Anfrage zurückziehen, solange die Gegenseite noch nicht geantwortet hat.
        own_open = a["created_by"] == ctx.user_id and a["created_by_org"] == ctx.org_id and not my_turn and (
            status == "requested" or (status == "proposed" and a["proposed_by_org"] == ctx.org_id))
        out = [x for x in out
               if x != "decline" and (x != "cancel" or own_open) and not (x == "propose" and status == "confirmed")]
    return out


def _refuse(c, ctx: Ctx, a: dict[str, Any], action: str, message: str) -> None:
    """409, wenn der Schritt gerade nicht passt; 403, wenn er nur an der Rolle scheitert."""
    if action in _actions(c, ctx, a):
        return
    if ctx.org_type == "facility" and ctx.role not in PFK_ROLES:
        as_pfk = Ctx({**ctx.user, "role": "pfk"}, ctx.org)
        if action in _actions(c, as_pfk, a):
            raise HTTPException(403, "Das entscheidet die Pflegefachkraft (§ 4 PflBG).")
    raise HTTPException(409, message)


def _row_out(c, ctx: Ctx, a: dict[str, Any]) -> dict[str, Any]:
    out = dict(a)
    locked = ctx.org_type != "facility" and _revoked(c, a)
    out["resident"] = resident_brief(c, a["resident_id"], identity_only=locked)
    out["facility"] = org_brief(c, a["facility_id"])
    out["partner"] = org_brief(c, a["partner_id"])
    out["awaiting_me"] = a["awaiting_org"] == ctx.org_id and not locked
    return out


def _detail(c, ctx: Ctx, a: dict[str, Any]) -> dict[str, Any]:
    out = _row_out(c, ctx, a)
    out["messages"] = messages.list_for(c, ctx, "appt", a["id"])
    out["events"] = audit.events_for(c, "appt", a["id"], ctx.org_id)
    out["consent_revoked"] = _revoked(c, a)
    out["actions"] = _actions(c, ctx, a)
    names = user_names(c, a["created_by"], a["feedback_by"], a["ack_by"])
    out["names"] = {k: names.get(a[k] or "", "") for k in ("created_by", "feedback_by", "ack_by")}
    return out


def _touch(c, appt_id: str, **changes: Any) -> None:
    changes["updated_at"] = now()
    sets = ", ".join(f"{k} = ?" for k in changes)
    c.execute(f"UPDATE appointments SET {sets} WHERE id = ?", (*changes.values(), appt_id))


def _both(a: dict[str, Any]) -> list[str]:
    return [a["facility_id"], a["partner_id"]]


# ---------------------------------------------------------------- Endpunkte

@router.get("")
def list_appointments(scope: Literal["active", "all"] = "active", resident_id: str | None = None,
                      ctx: Ctx = Depends(auth)):
    column = "facility_id" if ctx.org_type == "facility" else "partner_id"
    where, params = f"a.{column} = ?", [ctx.org_id]
    if scope == "active":
        where += (" AND (a.status IN ('requested','proposed','confirmed') "
                  "OR (a.status = 'done' AND a.feedback <> '' AND a.ack_at IS NULL))")
    if resident_id:
        where += " AND a.resident_id = ?"
        params.append(resident_id)
    with ro() as c:
        rows = many(c.execute(
            f"SELECT a.* FROM appointments a WHERE {where} "
            "ORDER BY CASE WHEN a.start_at IS NULL THEN 1 ELSE 0 END, a.start_at, a.updated_at DESC LIMIT 400",
            params,
        ))
        open_replies = messages.open_counts(c, ctx.org_id, "appt")
        out = []
        for a in rows:
            item = _row_out(c, ctx, a)
            item["open_reply"] = open_replies.get(a["id"], 0)
            item["consent_revoked"] = _revoked(c, a)
            out.append(item)
        return out


@router.post("")
def create_appointment(body: ApptIn, ctx: Ctx = Depends(auth)):
    start = _parse_start(body.start_at) if body.start_at else None
    with tx() as c:
        if ctx.org_type == "facility":
            facility_id, partner_id = ctx.org_id, body.partner_id
        else:
            facility_id, partner_id = body.facility_id, ctx.org_id
            if start is None:
                raise HTTPException(422, "Bitte einen konkreten Termin vorschlagen.")
        link = partnership(c, facility_id or "", partner_id)
        if link is None:
            raise HTTPException(422, "Diese Organisation ist nicht verknüpft.")
        if body.kind not in KINDS[link["partner_type"]]:
            raise HTTPException(422, "Diese Terminart passt nicht zum Partner.")
        resident_id = body.resident_id or None
        if link["partner_type"] == "practice" and not resident_id and body.kind != "other":
            raise HTTPException(422, "Bitte angeben, für wen der Termin ist.")
        if resident_id:
            if ctx.org_type == "facility":
                res = facility_resident(c, ctx, resident_id)
            else:
                res = c.execute("SELECT * FROM residents WHERE id = ? AND facility_id = ?",
                                (resident_id, facility_id)).fetchone()
                if res is None:
                    raise HTTPException(404, "Bewohner*in nicht gefunden.")
            if not res["active"]:
                raise HTTPException(409, "Die Bewohner*in ist nicht mehr aktiv.")
            if not has_consent(c, resident_id, partner_id):
                if ctx.org_type == "facility":
                    raise HTTPException(409, f"Für {link['partner_name']} ist keine Einwilligung dokumentiert.")
                raise HTTPException(404, "Bewohner*in nicht gefunden.")
        appt_id, ts = new_id(), now()
        number = next_number(c, "T")
        other = partner_id if ctx.org_type == "facility" else facility_id
        c.execute(
            "INSERT INTO appointments(id, number, facility_id, partner_id, resident_id, kind, reason, urgency, "
            "preferred, status, start_at, duration_min, location, transport, escort, transport_note, "
            "proposed_by_org, awaiting_org, created_by, created_by_org, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (appt_id, number, facility_id, partner_id, resident_id, body.kind, body.reason.strip(), body.urgency,
             body.preferred.strip(), "proposed" if start else "requested", start, body.duration_min,
             body.location.strip(), body.transport, int(body.escort), body.transport_note.strip(),
             ctx.org_id if start else None, other, ctx.user_id, ctx.org_id, ts, ts),
        )
        audit.log(c, ctx, "appt.create", "appt", appt_id, number, orgs=[other])
        return _detail(c, ctx, _load(c, ctx, appt_id))


@router.get("/{appt_id}")
def get_appointment(appt_id: str, ctx: Ctx = Depends(auth)):
    with ro() as c:
        return _detail(c, ctx, _load(c, ctx, appt_id))


@router.post("/{appt_id}/propose")
def propose(appt_id: str, body: ProposeIn, ctx: Ctx = Depends(auth)):
    """Termin vorschlagen, Gegenvorschlag machen oder einen bestätigten Termin verschieben."""
    start = _parse_start(body.start_at)
    with tx() as c:
        a = _load(c, ctx, appt_id)
        _refuse(c, ctx, a, "propose", "Ein Terminvorschlag ist gerade nicht möglich.")
        moved = a["status"] == "confirmed"
        _touch(c, appt_id, status="proposed", start_at=start, duration_min=body.duration_min,
               location=body.location.strip() or a["location"], proposed_by_org=ctx.org_id,
               awaiting_org=_other(ctx, a))
        audit.log(c, ctx, "appt.move" if moved else "appt.propose", "appt", appt_id, a["number"], orgs=_both(a))
        return _detail(c, ctx, _load(c, ctx, appt_id))


@router.post("/{appt_id}/confirm")
def confirm(appt_id: str, ctx: Ctx = Depends(auth)):
    with tx() as c:
        a = _load(c, ctx, appt_id)
        _refuse(c, ctx, a, "confirm", "Dieser Termin wartet nicht auf Ihre Bestätigung.")
        _touch(c, appt_id, status="confirmed", awaiting_org=None)
        audit.log(c, ctx, "appt.confirm", "appt", appt_id, a["number"], orgs=_both(a))
        return _detail(c, ctx, _load(c, ctx, appt_id))


@router.post("/{appt_id}/decline")
def decline(appt_id: str, body: ReasonIn, ctx: Ctx = Depends(auth)):
    with tx() as c:
        a = _load(c, ctx, appt_id)
        _refuse(c, ctx, a, "decline", "Ablehnen ist gerade nicht möglich.")
        _touch(c, appt_id, status="declined", awaiting_org=None, close_reason=body.reason.strip(),
               closed_by_org=ctx.org_id)
        audit.log(c, ctx, "appt.decline", "appt", appt_id, a["number"], orgs=_both(a))
        return _detail(c, ctx, _load(c, ctx, appt_id))


@router.post("/{appt_id}/cancel")
def cancel(appt_id: str, body: ReasonIn, ctx: Ctx = Depends(auth)):
    with tx() as c:
        a = _load(c, ctx, appt_id)
        _refuse(c, ctx, a, "cancel", "Absagen ist gerade nicht möglich.")
        _touch(c, appt_id, status="cancelled", awaiting_org=None, close_reason=body.reason.strip(),
               closed_by_org=ctx.org_id)
        audit.log(c, ctx, "appt.cancel", "appt", appt_id, a["number"], orgs=_both(a))
        return _detail(c, ctx, _load(c, ctx, appt_id))


@router.post("/{appt_id}/complete")
def complete(appt_id: str, body: CompleteIn, ctx: Ctx = Depends(auth)):
    """Termin hat stattgefunden. Die Praxis kann gleich eine Rückmeldung mitgeben."""
    with tx() as c:
        a = _load(c, ctx, appt_id)
        _refuse(c, ctx, a, "complete", "Nur bestätigte Termine lassen sich abschließen.")
        changes: dict[str, Any] = {"status": "done", "awaiting_org": None}
        feedback = body.feedback.strip()
        if feedback and ctx.org_id == a["partner_id"]:
            changes.update(feedback=feedback, feedback_by=ctx.user_id, feedback_at=now(),
                           awaiting_org=a["facility_id"])
        _touch(c, appt_id, **changes)
        audit.log(c, ctx, "appt.done", "appt", appt_id, a["number"], orgs=_both(a))
        return _detail(c, ctx, _load(c, ctx, appt_id))


@router.post("/{appt_id}/feedback")
def give_feedback(appt_id: str, body: FeedbackIn, ctx: Ctx = Depends(auth)):
    with tx() as c:
        a = _load(c, ctx, appt_id)
        _refuse(c, ctx, a, "feedback", "Eine Rückmeldung ist gerade nicht möglich.")
        _touch(c, appt_id, feedback=body.feedback.strip(), feedback_by=ctx.user_id, feedback_at=now(),
               awaiting_org=a["facility_id"])
        audit.log(c, ctx, "appt.feedback", "appt", appt_id, a["number"], orgs=_both(a))
        return _detail(c, ctx, _load(c, ctx, appt_id))


@router.post("/{appt_id}/ack")
def acknowledge(appt_id: str, ctx: Ctx = Depends(auth)):
    """Die Pflegefachkraft quittiert die Rückmeldung der Praxis."""
    need_pfk(ctx)
    with tx() as c:
        a = _load(c, ctx, appt_id)
        _refuse(c, ctx, a, "ack", "Es gibt keine offene Rückmeldung.")
        _touch(c, appt_id, ack_by=ctx.user_id, ack_at=now(), awaiting_org=None)
        audit.log(c, ctx, "appt.ack", "appt", appt_id, a["number"], orgs=_both(a))
        return _detail(c, ctx, _load(c, ctx, appt_id))


@router.post("/{appt_id}/messages")
def post_message(appt_id: str, body: MessageIn, ctx: Ctx = Depends(auth)):
    with tx() as c:
        a = _load(c, ctx, appt_id)
        _refuse(c, ctx, a, "message", "Zu diesem Termin sind keine Rückfragen mehr möglich.")
        messages.post(c, ctx, "appt", appt_id, _other(ctx, a), body.text, body.needs_reply, body.attachment_ids)
        _touch(c, appt_id)
        audit.log(c, ctx, "appt.message", "appt", appt_id, a["number"] + messages.attachment_note(body.attachment_ids),
                  orgs=_both(a))
        return _detail(c, ctx, _load(c, ctx, appt_id))
