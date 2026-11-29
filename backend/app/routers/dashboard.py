"""Übersicht: Was liegt bei meiner Organisation, was muss ich als Nächstes tun?"""
from __future__ import annotations

import datetime as dt
from typing import Any

from fastapi import APIRouter, Depends

from ..access import full_name
from ..config import settings
from ..db import local_now, many, ro, today
from ..security import PFK_ROLES, Ctx, auth
from ..services import meds
from . import appointments as appt_router
from . import rx as rx_router
from .residents import open_med_ids

router = APIRouter(prefix="/api")


def _task(kind: str, title: str, detail: str, link: str, level: str = "todo", ts: str = "") -> dict[str, Any]:
    return {"kind": kind, "title": title, "detail": detail, "link": link, "level": level, "ts": ts}


def _open_replies(c, ctx: Ctx, tasks: list[dict[str, Any]]) -> None:
    for row in c.execute(
        "SELECT m.entity, m.entity_id, m.created_at, m.from_org, o.name AS from_name, "
        "COALESCE(r.number, a.number) AS number FROM messages m JOIN orgs o ON o.id = m.from_org "
        "LEFT JOIN rx_requests r ON m.entity = 'rx' AND r.id = m.entity_id "
        "LEFT JOIN appointments a ON m.entity = 'appt' AND a.id = m.entity_id "
        "WHERE m.to_org = ? AND m.needs_reply = 1 AND m.resolved_at IS NULL ORDER BY m.created_at", (ctx.org_id,),
    ):
        # Nur Rückfragen, auf die man noch antworten kann: Vorgang offen, Einwilligung beider Seiten gültig.
        if row["entity"] == "rx":
            r = c.execute("SELECT * FROM rx_requests WHERE id = ?", (row["entity_id"],)).fetchone()
            if r is None or r["status"] in rx_router.FINAL or set(rx_router._revoked(c, dict(r))) & {ctx.org_id, row["from_org"]}:
                continue
        else:
            a = c.execute("SELECT * FROM appointments WHERE id = ?", (row["entity_id"],)).fetchone()
            if a is None or a["status"] in appt_router.CLOSED or appt_router._revoked(c, dict(a)):
                continue
        link = f"/rezepte/{row['entity_id']}" if row["entity"] == "rx" else f"/termine/{row['entity_id']}"
        tasks.append(_task("reply", "Rückfrage beantworten", f"{row['number']}, von {row['from_name']}", link,
                           "urgent", row["created_at"]))


def _appointment_tasks(c, ctx: Ctx, tasks: list[dict[str, Any]]) -> None:
    column = "facility_id" if ctx.org_type == "facility" else "partner_id"
    other = "partner_id" if ctx.org_type == "facility" else "facility_id"
    # Ohne Einwilligung hat die Praxis oder Apotheke bei diesem Termin nichts mehr zu tun.
    consent = "" if ctx.org_type == "facility" else (
        "AND (a.resident_id IS NULL OR EXISTS (SELECT 1 FROM consents k WHERE k.resident_id = a.resident_id "
        "AND k.org_id = a.partner_id AND k.revoked_at IS NULL))")
    rows = many(c.execute(
        f"SELECT a.*, o.name AS other_name, res.first_name, res.last_name FROM appointments a "
        f"JOIN orgs o ON o.id = a.{other} LEFT JOIN residents res ON res.id = a.resident_id "
        f"WHERE a.{column} = ? AND a.status IN ('requested','proposed','confirmed','done') {consent} ORDER BY a.updated_at",
        (ctx.org_id,),
    ))
    current = local_now()
    for a in rows:
        who = full_name(a) if a["last_name"] else a["other_name"]
        link = f"/termine/{a['id']}"
        if a["status"] in ("requested", "proposed") and a["awaiting_org"] == ctx.org_id:
            title = "Terminanfrage beantworten" if a["status"] == "requested" else "Terminvorschlag bestätigen"
            level = "urgent" if a["urgency"] == "urgent" else "todo"
            tasks.append(_task("appt", title, f"{a['number']}, {who}", link, level, a["updated_at"]))
        elif a["status"] == "done" and a["awaiting_org"] == ctx.org_id and ctx.role in PFK_ROLES:
            tasks.append(_task("appt_ack", "Rückmeldung der Praxis quittieren", f"{a['number']}, {who}", link,
                               "todo", a["updated_at"]))
        elif a["status"] == "confirmed" and a["start_at"] and a["start_at"] < current and ctx.org_type != "facility":
            tasks.append(_task("appt_done", "Termin abschließen und Rückmeldung geben", f"{a['number']}, {who}",
                               link, "todo", a["start_at"]))


def _agenda(c, ctx: Ctx) -> list[dict[str, Any]]:
    """Bestätigte Termine. Für Praxis und Apotheke nur mit gültiger Einwilligung – sonst kein Zimmer, kein Termin."""
    column = "facility_id" if ctx.org_type == "facility" else "partner_id"
    consent = "" if ctx.org_type == "facility" else (
        "AND (a.resident_id IS NULL OR EXISTS (SELECT 1 FROM consents k WHERE k.resident_id = a.resident_id "
        "AND k.org_id = a.partner_id AND k.revoked_at IS NULL))")
    other = "partner_id" if ctx.org_type == "facility" else "facility_id"
    start = dt.datetime.now().strftime("%Y-%m-%dT00:00")
    return many(c.execute(
        f"SELECT a.id, a.number, a.kind, a.start_at, a.duration_min, a.location, o.name AS other_name, "
        f"res.first_name, res.last_name, res.room FROM appointments a JOIN orgs o ON o.id = a.{other} "
        f"LEFT JOIN residents res ON res.id = a.resident_id "
        f"WHERE a.{column} = ? AND a.status = 'confirmed' AND a.start_at >= ? {consent} ORDER BY a.start_at LIMIT 8",
        (ctx.org_id, start),
    ))


@router.get("/dashboard")
def dashboard(ctx: Ctx = Depends(auth)):
    tasks: list[dict[str, Any]] = []
    stats: dict[str, int] = {}
    low: list[dict[str, Any]] = []
    is_pfk = ctx.role in PFK_ROLES
    week_end = (dt.datetime.now() + dt.timedelta(days=7)).strftime("%Y-%m-%dT23:59")
    with ro() as c:
        _open_replies(c, ctx, tasks)

        if ctx.org_type == "facility":
            for r in c.execute(
                "SELECT r.id, r.number, r.status, r.updated_at, res.first_name, res.last_name FROM rx_requests r "
                "JOIN residents res ON res.id = r.resident_id WHERE r.facility_id = ? "
                "AND r.status IN ('draft','issued','delivered') ORDER BY r.updated_at", (ctx.org_id,),
            ):
                detail, link = f"{r['number']}, {full_name(dict(r))}", f"/rezepte/{r['id']}"
                if not is_pfk:
                    continue
                if r["status"] == "draft":
                    tasks.append(_task("rx_release", "Rezeptanforderung prüfen und freigeben", detail, link, "todo", r["updated_at"]))
                elif r["status"] == "issued":
                    tasks.append(_task("rx_forward", "Verordnung liegt vor – an Apotheke weitergeben", detail, link, "todo", r["updated_at"]))
                else:
                    tasks.append(_task("rx_receive", "Lieferung prüfen und Wareneingang bestätigen", detail, link, "todo", r["updated_at"]))

            open_ids = open_med_ids(c, ctx.org_id)
            for m in c.execute(
                "SELECT m.*, r.first_name, r.last_name, r.room FROM medications m JOIN residents r ON r.id = m.resident_id "
                "WHERE r.facility_id = ? AND r.active = 1 AND m.active = 1", (ctx.org_id,),
            ):
                view = meds.view(dict(m), today(), settings.low_stock_days, open_ids)
                if view["level"] in ("low", "critical"):
                    low.append(view)
            low.sort(key=lambda m: (m["days_left"], m["last_name"]))
            for m in low:
                if m["open_request"]:
                    continue
                days = m["days_left"]
                span = "heute aufgebraucht" if days == 0 else f"reicht noch {days} Tag{'e' if days != 1 else ''}"
                tasks.append(_task("stock", f"{m['name']} {m['strength']}: Vorrat {span}".replace("  ", " "),
                                   full_name(m), f"/bewohner/{m['resident_id']}/medikation",
                                   "urgent" if m["level"] == "critical" else "todo"))

            for s in c.execute(
                "SELECT s.id, s.version, s.updated_at, r.id AS resident_id, r.first_name, r.last_name FROM sis s "
                "JOIN residents r ON r.id = s.resident_id WHERE s.facility_id = ? AND s.status = 'draft' AND r.active = 1",
                (ctx.org_id,),
            ):
                title = "SIS-Entwurf prüfen und freigeben" if is_pfk else "SIS-Entwurf weiterbearbeiten"
                tasks.append(_task("sis", title, f"{full_name(dict(s))}, Fassung {s['version']}",
                                   f"/bewohner/{s['resident_id']}/sis", "todo", s["updated_at"]))
            for n in c.execute(
                "SELECT n.resident_id, COUNT(*) AS n, MAX(n.created_at) AS ts, r.first_name, r.last_name "
                "FROM voice_notes n JOIN residents r ON r.id = n.resident_id "
                "WHERE n.facility_id = ? AND n.status <> 'used' AND r.active = 1 GROUP BY n.resident_id", (ctx.org_id,),
            ):
                tasks.append(_task("notes", f"{n['n']} Sprachnotiz{'en' if n['n'] != 1 else ''} noch nicht übernommen",
                                   full_name(dict(n)), f"/bewohner/{n['resident_id']}/notizen", "info", n["ts"]))

            stats["residents"] = c.execute("SELECT COUNT(*) AS n FROM residents WHERE facility_id = ? AND active = 1",
                                           (ctx.org_id,)).fetchone()["n"]
            stats["rx_open"] = c.execute(
                "SELECT COUNT(*) AS n FROM rx_requests WHERE facility_id = ? AND status NOT IN ('completed','rejected','cancelled')",
                (ctx.org_id,)).fetchone()["n"]
            stats["low_meds"] = sum(1 for m in low if not m["open_request"])
            stats["appts_week"] = c.execute(
                "SELECT COUNT(*) AS n FROM appointments WHERE facility_id = ? AND status = 'confirmed' AND start_at <= ? AND start_at >= ?",
                (ctx.org_id, week_end, local_now()[:10])).fetchone()["n"]

        elif ctx.org_type == "practice":
            for r in c.execute(
                "SELECT r.id, r.number, r.released_at, f.name AS facility_name, res.first_name, res.last_name "
                "FROM rx_requests r JOIN residents res ON res.id = r.resident_id JOIN orgs f ON f.id = r.facility_id "
                "WHERE r.practice_id = ? AND r.status = 'requested' AND EXISTS (SELECT 1 FROM consents k WHERE k.resident_id = r.resident_id AND k.org_id = ? AND k.revoked_at IS NULL) "
                "ORDER BY r.released_at", (ctx.org_id, ctx.org_id),
            ):
                title = "Rezeptanforderung entscheiden" if ctx.role == "arzt" else "Rezeptanforderung wartet auf ärztliche Entscheidung"
                tasks.append(_task("rx_decide", title, f"{r['number']}, {full_name(dict(r))}, {r['facility_name']}",
                                   f"/rezepte/{r['id']}", "todo" if ctx.role == "arzt" else "info", r["released_at"]))
            stats["rx_waiting"] = c.execute(
                "SELECT COUNT(*) AS n FROM rx_requests WHERE practice_id = ? AND status = 'requested' "
                "AND EXISTS (SELECT 1 FROM consents k WHERE k.resident_id = rx_requests.resident_id AND k.org_id = ? AND k.revoked_at IS NULL)", (ctx.org_id, ctx.org_id)).fetchone()["n"]
            stats["appts_week"] = c.execute(
                "SELECT COUNT(*) AS n FROM appointments WHERE partner_id = ? AND status = 'confirmed' AND start_at <= ? AND start_at >= ? "
                "AND (resident_id IS NULL OR EXISTS (SELECT 1 FROM consents k WHERE k.resident_id = appointments.resident_id AND k.org_id = appointments.partner_id AND k.revoked_at IS NULL))", (ctx.org_id, week_end, local_now()[:10])).fetchone()["n"]
            stats["appts_open"] = c.execute(
                "SELECT COUNT(*) AS n FROM appointments WHERE partner_id = ? AND status IN ('requested','proposed') "
                "AND (resident_id IS NULL OR EXISTS (SELECT 1 FROM consents k WHERE k.resident_id = appointments.resident_id AND k.org_id = appointments.partner_id AND k.revoked_at IS NULL))", (ctx.org_id,)).fetchone()["n"]
            stats["facilities"] = c.execute("SELECT COUNT(*) AS n FROM partnerships WHERE partner_id = ?",
                                            (ctx.org_id,)).fetchone()["n"]

        else:
            labels = {
                "at_pharmacy": ("rx_accept", "Neue Bestellung annehmen", "todo"),
                "in_progress": ("rx_ready", "Bestellung bereitstellen", "todo"),
                "ready": ("rx_deliver", "Auslieferung bestätigen", "todo"),
            }
            for r in c.execute(
                "SELECT r.id, r.number, r.status, r.updated_at, f.name AS facility_name, res.first_name, res.last_name "
                "FROM rx_requests r JOIN residents res ON res.id = r.resident_id JOIN orgs f ON f.id = r.facility_id "
                "WHERE r.pharmacy_id = ? AND r.forwarded_at IS NOT NULL AND r.status IN ('at_pharmacy','in_progress','ready') "
                "AND EXISTS (SELECT 1 FROM consents k WHERE k.resident_id = r.resident_id AND k.org_id = ? AND k.revoked_at IS NULL) "
                "ORDER BY r.updated_at", (ctx.org_id, ctx.org_id),
            ):
                kind, title, level = labels[r["status"]]
                tasks.append(_task(kind, title, f"{r['number']}, {full_name(dict(r))}, {r['facility_name']}",
                                   f"/rezepte/{r['id']}", level, r["updated_at"]))
            for key, states in (("orders_new", ("at_pharmacy",)), ("orders_open", ("in_progress", "ready")),
                                ("orders_delivered", ("delivered",))):
                marks = ",".join("?" * len(states))
                stats[key] = c.execute(
                    f"SELECT COUNT(*) AS n FROM rx_requests WHERE pharmacy_id = ? AND forwarded_at IS NOT NULL AND status IN ({marks}) "
                    "AND EXISTS (SELECT 1 FROM consents k WHERE k.resident_id = rx_requests.resident_id AND k.org_id = ? AND k.revoked_at IS NULL)", (ctx.org_id, *states, ctx.org_id)).fetchone()["n"]
            stats["facilities"] = c.execute("SELECT COUNT(*) AS n FROM partnerships WHERE partner_id = ?",
                                            (ctx.org_id,)).fetchone()["n"]

        _appointment_tasks(c, ctx, tasks)
        agenda = _agenda(c, ctx)

    order = {"urgent": 0, "todo": 1, "info": 2}
    tasks.sort(key=lambda t: order.get(t["level"], 3))
    return {"tasks": tasks, "stats": stats, "agenda": agenda, "low": low}
