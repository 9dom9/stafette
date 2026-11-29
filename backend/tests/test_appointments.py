from __future__ import annotations

import datetime as dt


def _make_past(appt_id: str) -> None:
    """Termin auf gestern legen – abschließen geht erst, wenn er begonnen hat."""
    from app import db
    yesterday = (dt.datetime.now() - dt.timedelta(days=1)).strftime("%Y-%m-%dT10:00")
    with db.tx() as c:
        c.execute("UPDATE appointments SET start_at = ? WHERE id = ?", (yesterday, appt_id))


def _in_days(days: int, hour: int = 10) -> str:
    return (dt.datetime.now() + dt.timedelta(days=days)).strftime(f"%Y-%m-%dT{hour:02d}:00")


def test_request_propose_confirm_complete_acknowledge(world):
    pfk, azubi, arzt, mfa = world.pfk, world.azubi, world.arzt, world.mfa
    rid = world.res["Beispiel"]["id"]
    a = azubi.ok(azubi.post("/appointments", {"partner_id": world.prax_id, "resident_id": rid, "kind": "home_visit",
                                              "reason": "Husten seit drei Tagen.", "urgency": "soon",
                                              "preferred": "diese Woche"}))
    aid = a["id"]
    assert a["status"] == "requested" and a["number"].startswith("T-") and a["actions"] == ["cancel", "message"]
    task = [t for t in mfa.ok(mfa.get("/dashboard"))["tasks"] if t["link"] == f"/termine/{aid}"]
    assert task and task[0]["title"] == "Terminanfrage beantworten"

    seen = mfa.ok(mfa.get(f"/appointments/{aid}"))
    assert seen["awaiting_me"] is True and seen["actions"] == ["propose", "decline", "message"]
    assert seen["resident"]["last_name"] == "Beispiel"
    assert mfa.post(f"/appointments/{aid}/confirm").status_code == 409                     # noch kein Termin
    assert mfa.post(f"/appointments/{aid}/propose", {"start_at": "2020-01-01T10:00"}).status_code == 422
    assert mfa.post(f"/appointments/{aid}/propose", {"start_at": "morgen"}).status_code == 422
    proposed = mfa.ok(mfa.post(f"/appointments/{aid}/propose", {"start_at": _in_days(2), "duration_min": 20,
                                                               "location": "Zimmer 7"}))
    assert proposed["status"] == "proposed" and proposed["awaiting_me"] is False
    assert mfa.post(f"/appointments/{aid}/confirm").status_code == 409                     # nicht selbst bestätigen

    # Gegenvorschlag der Einrichtung, dann Bestätigung durch die Praxis.
    counter = pfk.ok(pfk.post(f"/appointments/{aid}/propose", {"start_at": _in_days(3, 14)}))
    assert counter["awaiting_me"] is False and counter["location"] == "Zimmer 7"
    confirmed = arzt.ok(arzt.post(f"/appointments/{aid}/confirm"))
    assert confirmed["status"] == "confirmed" and confirmed["awaiting_org"] is None
    assert confirmed["actions"] == ["propose", "cancel", "message"]                 # abschließen erst ab Beginn
    assert aid in [x["id"] for x in pfk.ok(pfk.get("/dashboard"))["agenda"]]

    assert arzt.post(f"/appointments/{aid}/complete", {"feedback": "zu früh"}).status_code == 409  # liegt noch in der Zukunft
    _make_past(aid)
    done = arzt.ok(arzt.post(f"/appointments/{aid}/complete", {"feedback": "Bitte dreimal täglich inhalieren lassen."}))
    assert done["status"] == "done" and done["names"]["feedback_by"] == "Dr. Jonas Brandt"
    assert azubi.post(f"/appointments/{aid}/ack").status_code == 403                       # quittiert die Pflegefachkraft
    assert "ack" in pfk.ok(pfk.get(f"/appointments/{aid}"))["actions"]
    acked = pfk.ok(pfk.post(f"/appointments/{aid}/ack"))
    assert acked["names"]["ack_by"] == "Anna Keller" and acked["awaiting_org"] is None
    assert pfk.post(f"/appointments/{aid}/ack").status_code == 409
    assert [e["action"] for e in acked["events"]] == ["appt.create", "appt.propose", "appt.propose", "appt.confirm",
                                                      "appt.done", "appt.ack"]
    assert aid not in [x["id"] for x in pfk.ok(pfk.get("/appointments"))]
    assert aid in [x["id"] for x in pfk.ok(pfk.get("/appointments", params={"scope": "all"}))]


def test_feedback_can_follow_later(world):
    pfk, arzt = world.pfk, world.arzt
    confirmed = next(a for a in pfk.ok(pfk.get("/appointments")) if a["status"] == "confirmed")
    aid = confirmed["id"]
    _make_past(aid)
    pfk.ok(pfk.post(f"/appointments/{aid}/complete", {"feedback": "wird ignoriert"}))
    after = arzt.ok(arzt.get(f"/appointments/{aid}"))
    assert after["status"] == "done" and after["feedback"] == "" and "feedback" in after["actions"]
    assert pfk.post(f"/appointments/{aid}/feedback", {"feedback": "Einrichtung darf das nicht."}).status_code == 409
    given = arzt.ok(arzt.post(f"/appointments/{aid}/feedback", {"feedback": "Füße unauffällig, Kontrolle in vier Wochen."}))
    assert given["awaiting_org"] == pfk.org_id
    assert aid in [a["id"] for a in pfk.ok(pfk.get("/appointments"))]   # wieder offen, bis quittiert


def test_partner_proposes_and_facility_answers(world):
    pfk, mfa, apo = world.pfk, world.mfa, world.apo
    facility_id = pfk.org_id
    erika, walter = world.res["Mustermann"]["id"], world.res["Testmann"]["id"]
    assert mfa.post("/appointments", {"facility_id": facility_id, "resident_id": erika, "kind": "home_visit",
                                      "reason": "Routinevisite."}).status_code == 422       # ohne Termin kein Vorschlag
    # Ohne Einwilligung existiert die Person für die Praxis nicht.
    assert mfa.post("/appointments", {"facility_id": facility_id, "resident_id": walter, "kind": "home_visit",
                                      "reason": "Routinevisite.", "start_at": _in_days(5)}).status_code == 404
    assert mfa.post("/appointments", {"facility_id": facility_id, "resident_id": erika, "kind": "delivery",
                                      "reason": "Routinevisite.", "start_at": _in_days(5)}).status_code == 422
    a = mfa.ok(mfa.post("/appointments", {"facility_id": facility_id, "resident_id": erika, "kind": "home_visit",
                                          "reason": "Routinevisite.", "start_at": _in_days(5)}))
    assert a["status"] == "proposed" and a["awaiting_org"] == facility_id
    assert pfk.ok(pfk.get(f"/appointments/{a['id']}"))["actions"] == ["propose", "confirm", "decline", "message"]
    declined = pfk.ok(pfk.post(f"/appointments/{a['id']}/decline", {"reason": "An dem Tag ist Ausflug."}))
    assert declined["status"] == "declined" and declined["actions"] == []
    assert pfk.post(f"/appointments/{a['id']}/messages", {"text": "zu spät"}).status_code == 409

    # Apotheke: Termin ohne Bewohner*in (Begehung), Praxis sieht ihn nicht.
    b = apo.ok(apo.post("/appointments", {"facility_id": facility_id, "kind": "inspection",
                                          "reason": "Begehung Wohnbereich 2.", "start_at": _in_days(8, 9), "duration_min": 45}))
    assert b["resident"] is None
    assert world.arzt.get(f"/appointments/{b['id']}").status_code == 404
    pfk.ok(pfk.post(f"/appointments/{b['id']}/confirm"))
    cancelled = apo.ok(apo.post(f"/appointments/{b['id']}/cancel", {"reason": "Personalausfall, neuer Vorschlag folgt."}))
    assert cancelled["status"] == "cancelled" and cancelled["closed_by_org"] == apo.org_id


def test_facility_needs_consent_for_resident_appointments(world):
    pfk = world.pfk
    walter = world.res["Testmann"]["id"]
    r = pfk.post("/appointments", {"partner_id": world.prax_id, "resident_id": walter, "kind": "home_visit",
                                   "reason": "Blutdruck schwankt."})
    assert r.status_code == 409 and "Einwilligung" in r.json()["detail"]
    assert pfk.post("/appointments", {"partner_id": world.prax_id, "kind": "home_visit",
                                      "reason": "Ohne Person."}).status_code == 422
    assert pfk.post("/appointments", {"partner_id": "unbekannt", "kind": "other", "reason": "Test."}).status_code == 422


def test_appointment_questions_and_seeded_tasks(world):
    pfk, neuro, apo = world.pfk, world.neuro, world.apo
    kinds = [t["kind"] for t in pfk.ok(pfk.get("/dashboard"))["tasks"]]
    assert kinds.count("appt") == 2 and "appt_ack" in kinds and "rx_release" in kinds and "rx_receive" in kinds
    assert "stock" in kinds and "notes" in kinds
    request = next(a for a in neuro.ok(neuro.get("/appointments")) if a["status"] == "requested")
    assert request["transport"] == "wheelchair" and request["escort"] == 1 and request["awaiting_me"] is True
    asked = neuro.ok(neuro.post(f"/appointments/{request['id']}/messages", {"text": "Ist ein Liegendtransport nötig?",
                                                                           "needs_reply": True}))
    assert asked["messages"][0]["mine"] is True
    assert [t["kind"] for t in pfk.ok(pfk.get("/dashboard"))["tasks"]].count("reply") == 2
    assert apo.get(f"/appointments/{request['id']}").status_code == 404
    stats = pfk.ok(pfk.get("/dashboard"))["stats"]
    assert stats["residents"] == 4 and stats["rx_open"] == 4 and stats["low_meds"] == 1
    assert apo.ok(apo.get("/dashboard"))["stats"]["orders_new"] == 1
    assert world.arzt.ok(world.arzt.get("/dashboard"))["stats"]["rx_waiting"] == 1


def test_resident_views(world):
    pfk, arzt, apo, markt = world.pfk, world.arzt, world.apo, world.markt
    full = pfk.ok(pfk.get(f"/residents/{world.res['Probe']['id']}"))
    assert full["legal_rep"].startswith("Tochter") and len(full["consents"]) == 3 and full["care_level"] == 4
    brief = arzt.ok(arzt.get(f"/residents/{world.res['Probe']['id']}"))
    assert "legal_rep" not in brief and "care_level" not in brief and brief["facility"]["name"] == "Seniorenzentrum Lindenhof"
    assert {r["last_name"] for r in arzt.ok(arzt.get("/residents"))} == {"Mustermann", "Beispiel", "Probe"}
    assert {r["last_name"] for r in apo.ok(apo.get("/residents"))} == {"Mustermann", "Beispiel", "Probe"}
    assert markt.ok(markt.get("/residents")) == []
    row = world.res["Testmann"]
    assert row["low_meds"] == 1 and row["consent_orgs"] == [] and row["sis"] is None
    assert world.res["Probe"]["sis"] == {"status": "approved", "version": 1}
    created = pfk.ok(pfk.post("/residents", {"first_name": "Ilse", "last_name": "Neu", "birth_date": "1940-02-02",
                                             "room": "9", "practice_id": world.prax_id}))
    assert created["practice"]["name"] == "Hausarztpraxis Dr. Brandt" and created["pharmacy"] is None
    assert pfk.post("/residents", {"first_name": "Zu", "last_name": "Jung", "birth_date": "2999-01-01"}).status_code == 422
    assert world.azubi.post("/residents", {"first_name": "A", "last_name": "B", "birth_date": "1940-01-01"}).status_code == 403
    pfk.ok(pfk.patch(f"/residents/{created['id']}", {"active": False}))
    assert created["id"] not in [r["id"] for r in pfk.ok(pfk.get("/residents"))]
    assert created["id"] in [r["id"] for r in pfk.ok(pfk.get("/residents", params={"include_inactive": True}))]
