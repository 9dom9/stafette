from __future__ import annotations

import datetime as dt

from app.services import meds


def test_stock_arithmetic():
    today = dt.date(2026, 3, 10)
    med = {"id": "m", "prn": 0, "dose_morning": 1, "dose_noon": 0, "dose_evening": 1, "dose_night": 0,
           "stock": 14, "stock_date": "2026-03-07", "prn_note": ""}
    assert meds.daily_dose(med) == 2 and meds.remaining(med, today) == 8 and meds.days_left(med, today) == 4
    assert meds.level(med, today, 7) == "low" and meds.dose_text(med) == "1-0-1-0"
    assert meds.level({**med, "stock": 12}, today, 7) == "critical"
    assert meds.level({**med, "stock": 60}, today, 7) == "ok"
    assert meds.level({**med, "stock": None}, today, 7) == "unknown"
    assert meds.remaining({**med, "stock": 2}, today) == 0  # nie negativ
    prn = {**med, "prn": 1, "prn_note": "bei Schmerzen"}
    assert meds.level(prn, today, 7) == "prn" and meds.days_left(prn, today) is None
    assert meds.dose_text(prn) == "bei Bedarf: bei Schmerzen"
    assert meds.dose_text({**med, "dose_morning": 0.5}) == "0,5-0-1-0"
    view = meds.view(med, today, 7, {"m"})
    assert view["runs_out_on"] == "2026-03-14" and view["open_request"] is True


def test_medication_plan_and_low_stock(world):
    pfk, azubi = world.pfk, world.azubi
    low = {(m["last_name"], m["name"]): m for m in pfk.ok(pfk.get("/medications/low"))}
    assert low[("Testmann", "Bisoprolol")]["days_left"] == 4 and low[("Testmann", "Bisoprolol")]["open_request"] is False
    assert low[("Probe", "Levodopa/Benserazid")]["level"] == "critical"
    assert low[("Mustermann", "Metformin")]["open_request"] is True
    rid = world.res["Testmann"]["id"]
    body = {"name": "Ramipril", "strength": "2,5 mg", "form": "Tabletten", "dose_morning": 1, "pack_size": 100,
            "pack_norm": "N3", "stock": 50, "prescriber_id": world.prax_id}
    assert azubi.post(f"/residents/{rid}/medications", body).status_code == 403
    assert pfk.post(f"/residents/{rid}/medications", {**body, "prescriber_id": world.apo_id}).status_code == 422
    plan = {m["name"]: m for m in pfk.ok(pfk.post(f"/residents/{rid}/medications", body))}
    assert plan["Ramipril"]["days_left"] == 50 and plan["Ramipril"]["prescriber_name"] == "Hausarztpraxis Dr. Brandt"
    counted = {m["name"]: m for m in pfk.ok(pfk.post(f"/medications/{plan['Bisoprolol']['id']}/stock", {"stock": 30}))}
    assert counted["Bisoprolol"]["days_left"] == 30 and counted["Bisoprolol"]["level"] == "ok"
    paused = {m["name"]: m for m in pfk.ok(pfk.patch(f"/medications/{plan['Ramipril']['id']}", {"active": False}))}
    assert paused["Ramipril"]["active"] == 0
    assert world.arzt.get("/medications/low").status_code == 403


def _new_request(world, last_name, med_names, practice_id=None, pharmacy_id="default", by=None):
    by = by or world.pfk
    plan = world.meds(last_name)
    body = {"resident_id": world.res[last_name]["id"], "practice_id": practice_id or world.prax_id,
            "pharmacy_id": world.apo_id if pharmacy_id == "default" else pharmacy_id,
            "items": [{"medication_id": plan[n]["id"], "packs": 1} for n in med_names], "note": "Bitte bis Freitag."}
    return by.ok(by.post("/rx", body))


def test_direct_route_full_cycle(world):
    pfk, azubi, arzt, mfa, apo = world.pfk, world.azubi, world.arzt, world.mfa, world.apo
    rx = _new_request(world, "Mustermann", ["Ramipril", "Novaminsulfon"], by=azubi)
    rx_id = rx["id"]
    assert rx["status"] == "draft" and rx["number"].startswith("RA-") and rx["direct_possible"] is True
    assert [i["dosage"] for i in rx["items"]] == ["1-0-0-0", "bei Bedarf: bei Schmerzen bis zu 3 × 1 Tablette täglich"]
    assert "release" not in rx["actions"] and "edit" in rx["actions"]

    # Entwürfe sind intern: Praxis und Apotheke sehen sie nicht.
    assert arzt.get(f"/rx/{rx_id}").status_code == 404
    assert rx_id not in [r["id"] for r in arzt.ok(arzt.get("/rx"))]
    # Auszubildende melden Bedarf, geben aber nicht frei.
    assert azubi.post(f"/rx/{rx_id}/release").status_code == 403
    released = pfk.ok(pfk.post(f"/rx/{rx_id}/release"))
    assert released["status"] == "requested" and released["names"]["released_by"] == "Anna Keller"
    assert pfk.patch(f"/rx/{rx_id}", {"note": "zu spät"}).status_code == 409

    seen = arzt.ok(arzt.get(f"/rx/{rx_id}"))
    assert seen["resident"]["insurance_no"] and seen["note"] == "Bitte bis Freitag." and "decide" in seen["actions"]
    assert "checks" not in seen
    assert apo.get(f"/rx/{rx_id}").status_code == 404
    items = seen["items"]
    decision = {"items": [{"id": items[0]["id"], "decision": "issued"},
                          {"id": items[1]["id"], "decision": "rejected", "note": ""}]}
    assert mfa.post(f"/rx/{rx_id}/decide", decision).status_code == 403                 # nur Ärzt*innen
    assert arzt.post(f"/rx/{rx_id}/decide", decision).status_code == 422                # Ablehnung ohne Grund
    decision["items"][1]["note"] = "Bedarf zuletzt nicht genutzt, bitte erst Rücksprache."
    assert arzt.post(f"/rx/{rx_id}/decide", {"items": decision["items"][:1]}).status_code == 422  # unvollständig
    token = {**decision, "reference": "Task/160.000.000.000.000.01/$accept?ac=" + "ab" * 32}
    assert arzt.post(f"/rx/{rx_id}/decide", token).status_code == 422                   # keine Token speichern
    done = arzt.ok(arzt.post(f"/rx/{rx_id}/decide", {**decision, "reference": "E-Rezept über TI ausgestellt"}))
    # Heimversorgungsvertrag + Absprache + Einwilligung: direkt zur Apotheke.
    assert done["status"] == "at_pharmacy" and done["route"] == "direct"
    assert arzt.post(f"/rx/{rx_id}/decide", decision).status_code == 409

    order = apo.ok(apo.get(f"/rx/{rx_id}"))
    assert [i["name"] for i in order["items"]] == ["Ramipril"]   # nur Verordnetes
    assert order["note"] == "" and order["actions"] == ["accept", "ready", "message"]
    assert world.markt.get(f"/rx/{rx_id}").status_code == 404
    item_id = order["items"][0]["id"]
    assert apo.post(f"/rx/{rx_id}/pharmacy", {"step": "deliver"}).status_code == 409
    apo.ok(apo.post(f"/rx/{rx_id}/pharmacy", {"step": "accept", "planned_delivery": "2026-12-01"}))
    assert apo.post(f"/rx/{rx_id}/pharmacy", {"step": "ready"}).status_code == 409      # Verfügbarkeit fehlt
    assert apo.post(f"/rx/{rx_id}/pharmacy", {"step": "ready", "items": [{"id": item_id, "status": "unavailable"}]}).status_code == 422
    ready = world.pta.ok(world.pta.post(f"/rx/{rx_id}/pharmacy", {"step": "ready", "items": [{"id": item_id, "status": "available"}]}))
    assert ready["status"] == "ready" and ready["planned_delivery"] == "2026-12-01"
    assert pfk.post(f"/rx/{rx_id}/receive", {}).status_code == 409                      # noch nicht geliefert
    apo.ok(apo.post(f"/rx/{rx_id}/pharmacy", {"step": "deliver"}))

    before = world.meds("Mustermann")["Ramipril"]
    assert azubi.post(f"/rx/{rx_id}/receive", {}).status_code == 403
    final = pfk.ok(pfk.post(f"/rx/{rx_id}/receive", {}))
    assert final["status"] == "completed" and final["actions"] == []
    after = world.meds("Mustermann")
    assert after["Ramipril"]["remaining"] == before["remaining"] + 100
    assert after["Ramipril"]["open_request"] is False
    assert after["Novaminsulfon"]["remaining"] == 14        # abgelehnt, nichts eingebucht

    actions = [e["action"] for e in final["events"]]
    assert actions == ["rx.create", "rx.release", "rx.issue", "rx.route_direct", "rx.pharmacy_accept",
                       "rx.pharmacy_ready", "rx.pharmacy_deliver", "rx.receive"]
    # Jede Partei sieht nur den Teil des Verlaufs, an dem sie beteiligt war.
    assert [e["action"] for e in arzt.ok(arzt.get(f"/rx/{rx_id}"))["events"]][0] == "rx.release"
    assert [e["action"] for e in apo.ok(apo.get(f"/rx/{rx_id}"))["events"]][0] == "rx.route_direct"
    assert pfk.ok(pfk.get("/audit/verify"))["ok"] is True


def test_without_agreement_the_facility_forwards(world):
    pfk, neuro, apo = world.pfk, world.neuro, world.apo
    rx = _new_request(world, "Probe", ["Quetiapin"], practice_id=world.neuro_id)
    assert rx["direct_possible"] is False
    pfk.ok(pfk.post(f"/rx/{rx['id']}/release"))
    item = neuro.ok(neuro.get(f"/rx/{rx['id']}"))["items"][0]
    issued = neuro.ok(neuro.post(f"/rx/{rx['id']}/decide", {"items": [{"id": item["id"], "decision": "issued"}]}))
    assert issued["status"] == "issued" and issued["route"] is None
    assert apo.get(f"/rx/{rx['id']}").status_code == 404
    view = pfk.ok(pfk.get(f"/rx/{rx['id']}"))
    assert {"forward", "receive"} <= set(view["actions"])
    # Markt-Apotheke: keine Einwilligung – freie Apothekenwahl wird nicht übergangen.
    assert pfk.post(f"/rx/{rx['id']}/forward", {"pharmacy_id": world.markt_id}).status_code == 409
    assert pfk.post(f"/rx/{rx['id']}/forward", {"pharmacy_id": world.prax_id}).status_code == 422
    forwarded = pfk.ok(pfk.post(f"/rx/{rx['id']}/forward", {}))
    assert forwarded["status"] == "at_pharmacy" and forwarded["route"] == "via_facility"
    assert apo.ok(apo.get(f"/rx/{rx['id']}"))["status"] == "at_pharmacy"


def test_release_needs_consent_and_complete_data(world):
    pfk = world.pfk
    rx = _new_request(world, "Testmann", ["Bisoprolol"], pharmacy_id=world.markt_id)
    labels = {c["label"]: c for c in rx["checks"]}
    assert labels["Einwilligung für die Praxis dokumentiert"]["ok"] is False
    blocked = pfk.post(f"/rx/{rx['id']}/release")
    assert blocked.status_code == 409 and "Einwilligung für die Praxis" in blocked.json()["detail"]
    rid = world.res["Testmann"]["id"]
    assert world.azubi.post(f"/residents/{rid}/consents", {"org_id": world.prax_id, "granted_on": "2026-01-05",
                                                           "granted_by": "Herr Testmann selbst"}).status_code == 403
    detail = pfk.ok(pfk.post(f"/residents/{rid}/consents", {"org_id": world.prax_id, "granted_on": "2026-01-05",
                                                           "granted_by": "Herr Testmann selbst"}))
    assert detail["consents"][0]["org_name"] == "Hausarztpraxis Dr. Brandt"
    assert pfk.post(f"/residents/{rid}/consents", {"org_id": world.prax_id, "granted_on": "2026-01-05",
                                                   "granted_by": "nochmal"}).status_code == 409
    pfk.ok(pfk.patch(f"/residents/{rid}", {"insurance_no": ""}))
    blocked = pfk.post(f"/rx/{rx['id']}/release")
    assert blocked.status_code == 409 and "Versichertennummer" in blocked.json()["detail"]
    pfk.ok(pfk.patch(f"/residents/{rid}", {"insurance_no": "X000000099"}))
    assert pfk.ok(pfk.post(f"/rx/{rx['id']}/release"))["status"] == "requested"
    # Widerruf: Die Praxis findet die Person nicht mehr in ihrer Liste.
    assert rid in [r["id"] for r in world.arzt.ok(world.arzt.get("/residents"))]
    consent_id = pfk.ok(pfk.get(f"/residents/{rid}"))["consents"][0]["id"]
    pfk.ok(pfk.post(f"/consents/{consent_id}/revoke"))
    assert rid not in [r["id"] for r in world.arzt.ok(world.arzt.get("/residents"))]
    assert world.arzt.get(f"/residents/{rid}").status_code == 404


def test_reject_all_and_cancel(world):
    pfk, arzt = world.pfk, world.arzt
    rx = _new_request(world, "Mustermann", ["Ramipril"])
    assert pfk.post(f"/rx/{rx['id']}/cancel", {"reason": "x"}).status_code == 422
    cancelled = pfk.ok(pfk.post(f"/rx/{rx['id']}/cancel", {"reason": "Doppelt angelegt."}))
    assert cancelled["status"] == "cancelled" and cancelled["actions"] == []
    rx = _new_request(world, "Mustermann", ["Ramipril"])
    pfk.ok(pfk.post(f"/rx/{rx['id']}/release"))
    item = arzt.ok(arzt.get(f"/rx/{rx['id']}"))["items"][0]
    out = arzt.ok(arzt.post(f"/rx/{rx['id']}/decide", {"items": [{"id": item["id"], "decision": "rejected",
                                                                "note": "Wird beim Hausbesuch neu bewertet."}]}))
    assert out["status"] == "rejected"
    assert pfk.post(f"/rx/{rx['id']}/cancel", {"reason": "zu spät"}).status_code == 409
    assert world.meds("Mustermann")["Ramipril"]["open_request"] is False


def test_request_validation(world):
    pfk = world.pfk
    erika, heinz = world.meds("Mustermann"), world.meds("Beispiel")
    base = {"resident_id": world.res["Mustermann"]["id"], "practice_id": world.prax_id}
    assert pfk.post("/rx", {**base, "items": []}).status_code == 422
    assert pfk.post("/rx", {**base, "items": [{"medication_id": heinz["Torasemid"]["id"]}]}).status_code == 422
    twice = [{"medication_id": erika["Ramipril"]["id"]}, {"medication_id": erika["Ramipril"]["id"]}]
    assert pfk.post("/rx", {**base, "items": twice}).status_code == 422
    assert pfk.post("/rx", {**base, "practice_id": world.apo_id, "items": twice[:1]}).status_code == 422
    assert world.arzt.post("/rx", {**base, "items": twice[:1]}).status_code == 403


def test_btm_is_flagged_and_drafts_are_editable(world):
    pfk = world.pfk
    draft = next(r for r in pfk.ok(pfk.get("/rx")) if r["status"] == "draft")
    assert draft["has_btm"] is True
    detail = pfk.ok(pfk.get(f"/rx/{draft['id']}"))
    assert any("Betäubungsmittel" in c["label"] and c["level"] == "info" for c in detail["checks"])
    heinz = world.meds("Beispiel")
    changed = pfk.ok(pfk.patch(f"/rx/{draft['id']}", {"items": [{"medication_id": heinz["Macrogol"]["id"], "packs": 2}],
                                                     "pharmacy_id": None, "note": "geändert"}))
    assert [i["name"] for i in changed["items"]] == ["Macrogol"] and changed["items"][0]["packs"] == 2
    assert changed["pharmacy"] is None and changed["has_btm"] is False


def test_questions_go_to_one_party_only(world):
    pfk, arzt, mfa, apo = world.pfk, world.arzt, world.mfa, world.apo
    seeded = next(r for r in pfk.ok(pfk.get("/rx")) if r["status"] == "requested")
    assert seeded["open_reply"] == 1
    tasks = pfk.ok(pfk.get("/dashboard"))["tasks"]
    assert tasks[0]["kind"] == "reply" and tasks[0]["link"] == f"/rezepte/{seeded['id']}"
    detail = pfk.ok(pfk.get(f"/rx/{seeded['id']}"))
    assert detail["messages"][0]["open_for_me"] is True and detail["messages"][0]["from_name"] == "Melanie Schubert"
    assert pfk.post(f"/rx/{seeded['id']}/messages", {"to_org": world.apo_id, "text": "Hallo"}).status_code == 422  # nicht beteiligt
    answered = pfk.ok(pfk.post(f"/rx/{seeded['id']}/messages", {"to_org": world.prax_id, "text": "Karte liegt am Dienstag bereit."}))
    assert answered["messages"][0]["resolved_at"] and len(answered["messages"]) == 2
    assert not [t for t in pfk.ok(pfk.get("/dashboard"))["tasks"] if t["kind"] == "reply"]
    assert len(mfa.ok(mfa.get(f"/rx/{seeded['id']}"))["messages"]) == 2

    # Sobald die Apotheke beteiligt ist, bleibt der Austausch Praxis–Einrichtung für sie unsichtbar.
    items = arzt.ok(arzt.get(f"/rx/{seeded['id']}"))["items"]
    arzt.ok(arzt.post(f"/rx/{seeded['id']}/decide", {"items": [{"id": i["id"], "decision": "issued"} for i in items]}))
    assert apo.ok(apo.get(f"/rx/{seeded['id']}"))["messages"] == []
    asked = apo.ok(apo.post(f"/rx/{seeded['id']}/messages", {"to_org": world.prax_id, "needs_reply": True,
                                                            "text": "Pantoprazol 40 mg ist nicht lieferbar – 20 mg als Ersatz möglich?"}))
    assert len(asked["messages"]) == 1
    assert len(pfk.ok(pfk.get(f"/rx/{seeded['id']}"))["messages"]) == 2      # Einrichtung sieht die Rückfrage nicht
    assert [t["kind"] for t in arzt.ok(arzt.get("/dashboard"))["tasks"]][0] == "reply"


def test_lists_are_scoped(world):
    assert {r["status"] for r in world.pfk.ok(world.pfk.get("/rx"))} == {"draft", "requested", "at_pharmacy", "delivered"}
    assert {r["status"] for r in world.arzt.ok(world.arzt.get("/rx"))} == {"requested", "at_pharmacy"}
    assert {r["status"] for r in world.neuro.ok(world.neuro.get("/rx"))} == {"delivered"}
    assert {r["status"] for r in world.apo.ok(world.apo.get("/rx"))} == {"at_pharmacy", "delivered"}
    assert world.markt.ok(world.markt.get("/rx")) == []
    gerda = world.res["Probe"]["id"]
    assert [r["resident_id"] for r in world.pfk.ok(world.pfk.get("/rx", params={"resident_id": gerda}))] == [gerda]
