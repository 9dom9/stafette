"""Nachgezogene Prüfungen: Aussage-Umkehr in der Formulierungshilfe, Papierrezepte, doppelte Buchung."""
from __future__ import annotations

import threading

from app.services.sis_logic import missing_check
from conftest import Api


def test_missing_check_catches_dropped_negations_numbers_and_invented_quotes():
    source = "Zeitlich ist sie nicht immer sicher orientiert. Vor 2 Wochen ist sie gestürzt. Sie sagt: Ich möchte nach Hause."
    same = "Sie ist zeitlich nicht immer sicher orientiert und vor 2 Wochen gestürzt. Sie sagt: „Ich möchte nach Hause.“"
    assert missing_check(same, source) == {"dropped": [], "added": [], "moved": [], "quotes": []}
    worse = "Sie ist zeitlich immer sicher orientiert und vor Wochen gestürzt. Sie sagt: „Ich will sofort nach Hause.“"
    result = missing_check(worse, source)
    assert result["dropped"] == ["nicht", "2"] and result["quotes"] == ["Ich will sofort nach Hause."]
    assert missing_check("Sie hat Schmerzen.", "Sie hat keine Schmerzen.")["dropped"] == ["nicht"]  # „kein“ zählt als Verneinung


def test_wording_help_reports_a_lost_negation(world, fake_ollama):
    pfk, rid = world.pfk, world.res["Mustermann"]["id"]
    draft = pfk.ok(pfk.post(f"/residents/{rid}/sis/draft"))
    pfk.ok(pfk.patch(f"/sis/{draft['id']}", {"fields": {"tf1": "Zeitlich ist sie nicht immer sicher orientiert."}}))
    fake_ollama.reply = "Sie ist zeitlich immer sicher orientiert."
    out = pfk.ok(pfk.post(f"/sis/{draft['id']}/suggest", {"field": "tf1"}))
    # Kein einziges neues Wort – und trotzdem das Gegenteil. Genau das muss auffallen.
    assert out["flagged"] == [] and out["dropped"] == ["nicht"] and out["unquoted"] == []


def test_btm_never_takes_the_direct_route(world):
    pfk, arzt, apo = world.pfk, world.arzt, world.apo
    # Oxycodon für Herrn Beispiel: Vertrag, Absprache und Einwilligung liegen vor – trotzdem kein Direktweg.
    draft = next(r for r in pfk.ok(pfk.get("/rx")) if r["status"] == "draft")
    assert pfk.ok(pfk.get(f"/rx/{draft['id']}"))["direct_possible"] is False
    pfk.ok(pfk.post(f"/rx/{draft['id']}/release"))
    item = arzt.ok(arzt.get(f"/rx/{draft['id']}"))["items"][0]
    decided = arzt.ok(arzt.post(f"/rx/{draft['id']}/decide", {"items": [{"id": item["id"], "decision": "issued"}]}))
    assert decided["status"] == "issued" and decided["route"] is None
    assert apo.get(f"/rx/{draft['id']}").status_code == 404
    assert pfk.ok(pfk.post(f"/rx/{draft['id']}/forward", {}))["route"] == "via_facility"


def test_goods_receipt_books_stock_exactly_once(world):
    pfk = world.pfk
    delivered = next(r for r in pfk.ok(pfk.get("/rx")) if r["status"] == "delivered")
    before = world.meds("Probe")["Levodopa/Benserazid"]["remaining"]
    codes: list[int] = []

    def receive(api: Api) -> None:
        codes.append(api.post(f"/rx/{delivered['id']}/receive", {}).status_code)

    # Zwei Pflegefachkräfte bestätigen im selben Moment.
    threads = [threading.Thread(target=receive, args=(Api(name),)) for name in ("pfk", "leitung")]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(codes) == [200, 409]
    assert world.meds("Probe")["Levodopa/Benserazid"]["remaining"] == before + 100
    assert pfk.post(f"/rx/{delivered['id']}/receive", {}).status_code == 409


def test_status_cannot_be_set_through_the_edit_endpoints(world):
    """Kein Umweg zur Freigabe: unbekannte Felder werden ignoriert, der Zustand ändert sich nur über die Aktion."""
    azubi, rid = world.azubi, world.res["Mustermann"]["id"]
    draft = azubi.ok(azubi.post(f"/residents/{rid}/sis/draft"))
    after = azubi.ok(azubi.patch(f"/sis/{draft['id']}", {"status": "approved", "approved_by": "x", "talk_with": "Frau M."}))
    assert after["status"] == "draft" and after["approved_by"] is None and after["talk_with"] == "Frau M."
    rx = next(r for r in azubi.ok(azubi.get("/rx")) if r["status"] == "draft")
    changed = azubi.ok(azubi.patch(f"/rx/{rx['id']}", {"status": "completed", "released_by": "x", "note": "n"}))
    assert changed["status"] == "draft" and changed["released_at"] is None
    # Apotheke und Praxis können die Schritte der anderen nicht auslösen.
    seeded = next(r for r in world.apo.ok(world.apo.get("/rx")) if r["status"] == "at_pharmacy")
    for call in (world.apo.post(f"/rx/{seeded['id']}/decide", {"items": [{"id": "x", "decision": "issued"}]}),
                 world.apo.post(f"/rx/{seeded['id']}/receive", {}), world.apo.post(f"/rx/{seeded['id']}/release"),
                 world.arzt.post(f"/rx/{seeded['id']}/pharmacy", {"step": "deliver"}),
                 world.arzt.post(f"/rx/{seeded['id']}/receive", {})):
        assert call.status_code == 403


def test_paper_only_items_never_take_the_direct_route(world):
    """Muster-16-Verordnungen (z. B. apothekenpflichtige Medizinprodukte) gibt es nicht als E-Rezept."""
    pfk, arzt = world.pfk, world.arzt
    rid = world.res["Mustermann"]["id"]
    plan = {m["name"]: m for m in pfk.ok(pfk.post(f"/residents/{rid}/medications", {
        "name": "Wundauflage", "strength": "10 x 10 cm", "form": "Verband", "pack_size": 10, "paper_rx": True,
        "prescriber_id": world.prax_id}))}
    assert plan["Wundauflage"]["paper_rx"] == 1
    rx = pfk.ok(pfk.post("/rx", {"resident_id": rid, "practice_id": world.prax_id, "pharmacy_id": world.apo_id,
                                 "items": [{"medication_id": plan["Wundauflage"]["id"]},
                                           {"medication_id": plan["Ramipril"]["id"]}]}))
    assert rx["has_paper"] is True and rx["has_btm"] is False and rx["direct_possible"] is False
    assert any("Muster 16" in c["label"] for c in rx["checks"])
    pfk.ok(pfk.post(f"/rx/{rx['id']}/release"))
    items = arzt.ok(arzt.get(f"/rx/{rx['id']}"))["items"]
    both = arzt.ok(arzt.post(f"/rx/{rx['id']}/decide", {"items": [{"id": i["id"], "decision": "issued"} for i in items]}))
    assert both["status"] == "issued" and both["route"] is None and both["has_paper"] is True

    # Wird das Papierrezept abgelehnt, bleibt nur das E-Rezept – dann gilt wieder der Direktweg.
    rx2 = pfk.ok(pfk.post("/rx", {"resident_id": rid, "practice_id": world.prax_id, "pharmacy_id": world.apo_id,
                                  "items": [{"medication_id": plan["Novaminsulfon"]["id"]}]}))
    pfk.ok(pfk.patch(f"/medications/{plan['Novaminsulfon']['id']}", {"paper_rx": True}))
    assert pfk.ok(pfk.get(f"/rx/{rx2['id']}"))["has_paper"] is False  # Anforderung hält den Stand bei Anlage fest


def test_btm_original_has_a_deadline(world):
    import datetime as dt
    pfk, arzt = world.pfk, world.arzt
    draft = next(r for r in pfk.ok(pfk.get("/rx")) if r["status"] == "draft")
    assert pfk.ok(pfk.get(f"/rx/{draft['id']}"))["btm_deadline"] is None
    pfk.ok(pfk.post(f"/rx/{draft['id']}/release"))
    item = arzt.ok(arzt.get(f"/rx/{draft['id']}"))["items"][0]
    decided = arzt.ok(arzt.post(f"/rx/{draft['id']}/decide", {"items": [{"id": item["id"], "decision": "issued"}]}))
    issued_on = dt.datetime.fromisoformat(decided["decided_at"].replace("Z", "+00:00")).astimezone().date()
    assert decided["btm_deadline"] == (issued_on + dt.timedelta(days=7)).isoformat()
    assert pfk.ok(pfk.get(f"/rx/{draft['id']}"))["btm_deadline"] == decided["btm_deadline"]


def test_old_password_hashes_still_work_and_are_renewed(login):
    from app import db, security
    salt = "00" * 16
    legacy = security._scrypt("Altes-Kennwort-1", bytes.fromhex(salt), 1)  # Format der ersten Version, ohne Präfix
    with db.tx() as c:
        c.execute("UPDATE users SET pw_salt = ?, pw_hash = ? WHERE username = 'pta'", (salt, legacy))
    assert Api().post("/auth/login", {"username": "pta", "password": "falsch-falsch"}).status_code == 401
    assert Api("pta", "Altes-Kennwort-1").me["user"]["username"] == "pta"
    with db.ro() as c:
        row = c.execute("SELECT pw_salt, pw_hash FROM users WHERE username = 'pta'").fetchone()
    assert row["pw_hash"].startswith(f"s1${security.SCRYPT_P}$") and row["pw_salt"] != salt
    assert security.verify_password("Altes-Kennwort-1", row["pw_salt"], row["pw_hash"])
    assert Api("pta", "Altes-Kennwort-1").me["user"]["username"] == "pta"
    # Kaputte oder absurde Angaben im gespeicherten Hash führen nie zu einer Anmeldung.
    assert security.verify_password("x", salt, "s1$99$abc") is False
    assert security.verify_password("x", salt, "s1$kaputt") is False


def test_existing_database_gets_new_columns(fresh):
    from app import db
    with db.tx() as c:
        c.execute("ALTER TABLE medications DROP COLUMN paper_rx")
        c.execute("ALTER TABLE rx_items DROP COLUMN paper_rx")
    db.init_db()
    with db.ro() as c:
        for table in ("medications", "rx_items"):
            assert "paper_rx" in {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}
    assert Api("pfk").get("/medications/low").status_code == 200


# ------------------------------------------------------------ Version 0.1.2

def test_reversals_without_new_words_are_caught():
    # A: „ohne“ kommt dazu
    a = missing_check("Beim Gehen ohne den Rollator ist sie sicher.", "Beim Gehen mit dem Rollator ist sie sicher.")
    assert a["added"] == ["ohne"]
    # B: Die Verneinung wandert in einen anderen Satz – gleich oft vorhanden, trotzdem falsch
    b = missing_check("Sie lehnt das Insulin ab. Bei Schmerzen klingelt sie nicht sofort.",
                      "Sie lehnt das Insulin nicht ab. Bei Schmerzen klingelt sie sofort.")
    assert b["moved"] == ["nicht"] and b["dropped"] == [] and b["added"] == []
    # C: Zahlen tauschen die Plätze
    c = missing_check("Sie trinkt 10 Liter am Tag und ist vor 2 Monaten gestürzt.",
                      "Sie trinkt 2 Liter am Tag und ist vor 10 Monaten gestürzt.")
    assert sorted(c["moved"]) == ["10", "2"]
    assert missing_check("Sie trinkt kaum.", "Sie trinkt viel.")["added"] == ["kaum"]
    # Erlaubt: zwei Sätze zu einem zusammenziehen, ohne den Sinn zu ändern
    ok = missing_check("Sie geht mit dem Rollator und ist nicht schwindelig.",
                       "Sie geht mit dem Rollator. Sie ist nicht schwindelig.")
    assert ok == {"dropped": [], "added": [], "moved": [], "quotes": []}


def test_revoked_consent_stops_partners_from_acting(world):
    pfk, arzt, apo = world.pfk, world.arzt, world.apo
    rid = world.res["Mustermann"]["id"]
    seeded = next(r for r in arzt.ok(arzt.get("/rx")) if r["status"] == "requested")
    appt = next(a for a in arzt.ok(arzt.get("/appointments"))
                if a["resident"] and a["resident"]["id"] == rid and a["status"] == "confirmed")
    done = next(a for a in arzt.ok(arzt.get("/appointments")) if a["status"] == "done")
    consent = next(k for k in pfk.ok(pfk.get(f"/residents/{rid}"))["consents"] if k["org_id"] == world.prax_id)
    pfk.ok(pfk.post(f"/consents/{consent['id']}/revoke"))

    # Die Praxis sieht den Vorgang noch (Nachweis), kann aber nichts mehr tun.
    view = arzt.ok(arzt.get(f"/rx/{seeded['id']}"))
    assert view["consent_revoked"] is True and view["actions"] == []
    assert next(r for r in arzt.ok(arzt.get("/rx")) if r["id"] == seeded["id"])["consent_revoked"] is True
    tasks = [t["link"] for t in arzt.ok(arzt.get("/dashboard"))["tasks"]]
    assert f"/rezepte/{seeded['id']}" not in tasks and f"/termine/{appt['id']}" not in tasks
    items = [{"id": i["id"], "decision": "issued"} for i in view["items"]]
    assert arzt.post(f"/rx/{seeded['id']}/decide", {"items": items}).status_code == 409
    assert arzt.post(f"/rx/{seeded['id']}/messages", {"to_org": pfk.org_id, "text": "Hallo"}).status_code == 409
    assert arzt.get(f"/residents/{rid}").status_code == 404
    a_view = arzt.ok(arzt.get(f"/appointments/{appt['id']}"))
    assert a_view["consent_revoked"] is True and a_view["actions"] == []
    assert arzt.post(f"/appointments/{appt['id']}/complete", {"feedback": ""}).status_code == 409
    assert arzt.post(f"/appointments/{appt['id']}/messages", {"text": "Hallo"}).status_code == 409

    # Die Einrichtung sieht den Grund und kann beenden.
    facility_view = pfk.ok(pfk.get(f"/rx/{seeded['id']}"))
    assert facility_view["consent_revoked"] == ["Hausarztpraxis Dr. Brandt"] and "cancel" in facility_view["actions"]
    assert pfk.post(f"/rx/{seeded['id']}/messages", {"to_org": world.prax_id, "text": "x"}).status_code == 409
    assert pfk.ok(pfk.get(f"/appointments/{appt['id']}"))["actions"] == ["cancel"]
    assert pfk.ok(pfk.post(f"/appointments/{appt['id']}/cancel", {"reason": "Einwilligung widerrufen."}))["status"] == "cancelled"
    assert pfk.ok(pfk.get(f"/appointments/{done['id']}"))["actions"] == ["ack"]  # Gelesenes quittieren geht weiter

    # Apotheke: Widerruf während der Bestellung
    order = next(r for r in apo.ok(apo.get("/rx")) if r["status"] == "at_pharmacy")
    heinz = world.res["Beispiel"]["id"]
    k = next(k for k in pfk.ok(pfk.get(f"/residents/{heinz}"))["consents"] if k["org_id"] == world.apo_id)
    pfk.ok(pfk.post(f"/consents/{k['id']}/revoke"))
    assert apo.post(f"/rx/{order['id']}/pharmacy", {"step": "accept"}).status_code == 409
    cancelled = pfk.ok(pfk.post(f"/rx/{order['id']}/cancel", {"reason": "Einwilligung widerrufen."}))
    assert cancelled["status"] == "cancelled"


def test_trainee_cannot_end_what_a_pfk_released(world):
    azubi, pfk = world.azubi, world.pfk
    requested = next(r for r in azubi.ok(azubi.get("/rx")) if r["status"] == "requested")
    assert "cancel" not in azubi.ok(azubi.get(f"/rx/{requested['id']}"))["actions"]
    assert azubi.post(f"/rx/{requested['id']}/cancel", {"reason": "Versehen."}).status_code == 403
    confirmed = next(a for a in azubi.ok(azubi.get("/appointments")) if a["status"] == "confirmed")
    assert azubi.post(f"/appointments/{confirmed['id']}/cancel", {"reason": "Ausflug."}).status_code == 403
    assert azubi.post(f"/appointments/{confirmed['id']}/propose", {"start_at": "2099-01-01T10:00"}).status_code == 403
    proposed = next(a for a in azubi.ok(azubi.get("/appointments")) if a["status"] == "proposed" and a["awaiting_me"])
    assert azubi.post(f"/appointments/{proposed['id']}/decline", {"reason": "Passt nicht."}).status_code == 403
    # Bestätigen und Verschieben darf die Pflegehilfskraft weiterhin.
    assert azubi.ok(azubi.post(f"/appointments/{proposed['id']}/confirm"))["status"] == "confirmed"
    assert pfk.ok(pfk.post(f"/appointments/{confirmed['id']}/cancel", {"reason": "Ausflug."}))["status"] == "cancelled"


def test_receive_rejects_unknown_items_and_ready_falls_back(world):
    pfk, apo = world.pfk, world.apo
    delivered = next(r for r in pfk.ok(pfk.get("/rx")) if r["status"] == "delivered")
    assert pfk.post(f"/rx/{delivered['id']}/receive", {"items": [{"id": "fremd", "packs": 3}]}).status_code == 422
    order = next(r for r in apo.ok(apo.get("/rx")) if r["status"] == "at_pharmacy")
    item = apo.ok(apo.get(f"/rx/{order['id']}"))["items"][0]["id"]
    apo.ok(apo.post(f"/rx/{order['id']}/pharmacy", {"step": "ready", "items": [{"id": item, "status": "available"}]}))
    back = apo.ok(apo.post(f"/rx/{order['id']}/pharmacy", {"step": "update", "items": [
        {"id": item, "status": "unavailable", "note": "Lieferengpass beim Hersteller"}]}))
    assert back["status"] == "in_progress"


def test_release_uses_the_current_medication_plan(world):
    pfk = world.pfk
    rid = world.res["Mustermann"]["id"]
    plan = world.meds("Mustermann")
    rx = pfk.ok(pfk.post("/rx", {"resident_id": rid, "practice_id": world.prax_id, "pharmacy_id": world.apo_id,
                                 "items": [{"medication_id": plan["Ramipril"]["id"]}]}))
    assert rx["has_paper"] is False
    pfk.ok(pfk.patch(f"/medications/{plan['Ramipril']['id']}", {"paper_rx": True, "dose_morning": 2}))
    released = pfk.ok(pfk.post(f"/rx/{rx['id']}/release"))
    assert released["has_paper"] is True and released["items"][0]["dosage"] == "2-0-0-0"
    pfk.ok(pfk.patch(f"/medications/{plan['Metformin']['id']}", {"active": False}))
    rx2 = pfk.ok(pfk.post("/rx", {"resident_id": rid, "practice_id": world.prax_id,
                                  "items": [{"medication_id": plan["Pantoprazol"]["id"]}]}))
    pfk.ok(pfk.patch(f"/medications/{plan['Pantoprazol']['id']}", {"active": False}))
    assert pfk.post(f"/rx/{rx2['id']}/release").status_code == 409


def test_login_limit_is_per_device_and_password_change_is_limited(login):
    from fastapi.testclient import TestClient
    from app.main import app
    from conftest import PASSWORD

    attacker = TestClient(app, headers={"X-Stafette-Request": "1"}, client=("203.0.113.9", 5000))
    for _ in range(5):
        assert attacker.post("/api/auth/login", json={"username": "pfk", "password": "falsch"}).status_code == 401
    assert attacker.post("/api/auth/login", json={"username": "pfk", "password": PASSWORD}).status_code == 429
    # Die Kollegin am Stationsrechner kommt trotzdem hinein.
    assert Api("pfk").me["user"]["username"] == "pfk"

    api = Api("azubi")
    for _ in range(5):
        assert api.post("/auth/password", {"old_password": "falsch", "new_password": "neues-kennwort-1"}).status_code == 403
    assert api.post("/auth/password", {"old_password": PASSWORD, "new_password": "neues-kennwort-1"}).status_code == 429

    from app import security
    assert security.verify_password("x", "kein-hex", "s1$5$abc") is False


# ------------------------------------------------------------ Version 0.1.3

def test_flooding_the_list_never_lifts_a_lock(login, monkeypatch):
    from fastapi.testclient import TestClient
    from app import security
    from app.main import app
    from conftest import PASSWORD

    monkeypatch.setattr(security, "_MAX_KEYS", 40)
    attacker = TestClient(app, headers={"X-Stafette-Request": "1"}, client=("203.0.113.9", 5000))
    for _ in range(5):
        attacker.post("/api/auth/login", json={"username": "pfk", "password": "falsch"})
    # 400 erfundene Namen von vielen Adressen: Die Liste läuft über, die Sperre bleibt.
    for n in range(400):
        flood = TestClient(app, headers={"X-Stafette-Request": "1"}, client=(f"198.51.{n // 250}.{n % 250}", 6000))
        flood.post("/api/auth/login", json={"username": f"u{n}", "password": "x"})
    assert len(security._FAILS) <= 40 + 3  # Obergrenze plus die drei Einträge eines Versuchs
    assert attacker.post("/api/auth/login", json={"username": "pfk", "password": PASSWORD}).status_code == 429
    # Ein einzelnes Gerät kann nicht beliebig viele Namen durchprobieren.
    spray = TestClient(app, headers={"X-Stafette-Request": "1"}, client=("192.0.2.7", 7000))
    codes = [spray.post("/api/auth/login", json={"username": f"x{n}", "password": "y"}).status_code for n in range(31)]
    assert codes[-1] == 429 and codes[:30] == [401] * 30


def test_trusted_proxy_header(monkeypatch):
    from types import SimpleNamespace
    from app import security
    # Der Browser schickt eine erfundene Adresse mit, der Proxy hängt die echte (10.0.0.8) hinten an.
    request = SimpleNamespace(headers={"x-forwarded-for": "6.6.6.6, 10.0.0.8"}, client=SimpleNamespace(host="127.0.0.1"))
    assert security.client_of(request) == "127.0.0.1"           # ohne Einstellung zählt die echte Verbindung
    monkeypatch.setattr(security, "TRUST_PROXY", True)
    assert security.client_of(request) == "10.0.0.8"            # die angehängte, nicht die erfundene
    # Wer den Proxy umgeht und direkt anfragt, kann sich keine Adresse aussuchen.
    direct = SimpleNamespace(headers={"x-forwarded-for": "6.6.6.6"}, client=SimpleNamespace(host="192.168.1.50"))
    assert security.client_of(direct) == "192.168.1.50"


def test_facility_actions_after_practice_revocation(world):
    pfk, arzt, azubi = world.pfk, world.arzt, world.azubi
    rid = world.res["Mustermann"]["id"]
    seeded = next(r for r in pfk.ok(pfk.get("/rx")) if r["status"] == "requested")
    items = arzt.ok(arzt.get(f"/rx/{seeded['id']}"))["items"]
    arzt.ok(arzt.post(f"/rx/{seeded['id']}/decide", {"items": [{"id": i["id"], "decision": "issued"} for i in items]}))
    # Die Linden-Apotheke hat Einwilligung, Vertrag und Absprache: der Vorgang ging direkt weiter.
    # Für den Fall „verordnet, dann Widerruf“ braucht es einen Vorgang über die Einrichtung:
    plan = world.meds("Mustermann")
    rx = pfk.ok(pfk.post("/rx", {"resident_id": rid, "practice_id": world.prax_id,
                                 "items": [{"medication_id": plan["Ramipril"]["id"]}]}))
    pfk.ok(pfk.post(f"/rx/{rx['id']}/release"))
    item = arzt.ok(arzt.get(f"/rx/{rx['id']}"))["items"][0]
    arzt.ok(arzt.post(f"/rx/{rx['id']}/decide", {"items": [{"id": item["id"], "decision": "issued"}]}))
    consent = next(k for k in pfk.ok(pfk.get(f"/residents/{rid}"))["consents"] if k["org_id"] == world.prax_id)
    pfk.ok(pfk.post(f"/consents/{consent['id']}/revoke"))

    view = pfk.ok(pfk.get(f"/rx/{rx['id']}"))
    assert {"forward", "receive", "cancel"} <= set(view["actions"]) and "message" not in view["actions"]
    row = next(r for r in pfk.ok(pfk.get("/rx")) if r["id"] == rx["id"])
    assert row["consent_revoked"] is True
    assert azubi.post(f"/rx/{rx['id']}/cancel", {"reason": "Widerruf."}).status_code == 403
    # Nach dem Widerruf sieht die Praxis keine aktuellen Angaben mehr.
    pfk.ok(pfk.patch(f"/residents/{rid}", {"room": "99"}))
    seen = arzt.ok(arzt.get(f"/rx/{rx['id']}"))["resident"]
    assert seen["last_name"] == "Mustermann" and seen["room"] == "" and seen["insurance_no"] == ""
    listed = next(r for r in arzt.ok(arzt.get("/rx?scope=all")) if r["id"] == rx["id"])
    assert listed["room"] == "" and listed["consent_revoked"] is True
    # Abholung ohne Apotheke: bleibt im Verlauf erkennbar.
    done = pfk.ok(pfk.post(f"/rx/{rx['id']}/receive", {}))
    assert done["route"] == "pickup" and "rx.pickup" in [e["action"] for e in done["events"]]


def test_trainee_appointment_rules(world):
    azubi, mfa = world.azubi, world.mfa
    import datetime as dt
    soon = (dt.datetime.now() + dt.timedelta(days=4)).strftime("%Y-%m-%dT10:00")
    rid = world.res["Mustermann"]["id"]
    mine = azubi.ok(azubi.post("/appointments", {"partner_id": world.prax_id, "resident_id": rid,
                                                 "kind": "home_visit", "reason": "Blutdruck.", "start_at": soon}))
    assert mine["status"] == "proposed" and "cancel" in mine["actions"]      # eigener, unbeantworteter Vorschlag
    assert azubi.ok(azubi.post(f"/appointments/{mine['id']}/cancel", {"reason": "Doppelt angelegt."}))["status"] == "cancelled"
    other = azubi.ok(azubi.post("/appointments", {"partner_id": world.prax_id, "resident_id": rid,
                                                  "kind": "home_visit", "reason": "Fußkontrolle.", "start_at": soon}))
    mfa.ok(mfa.post(f"/appointments/{other['id']}/confirm"))
    view = azubi.ok(azubi.get(f"/appointments/{other['id']}"))
    assert view["actions"] == ["message"]            # nicht verschieben, nicht absagen, vor Beginn nicht abschließen
    from test_appointments import _make_past
    _make_past(other["id"])
    assert azubi.ok(azubi.get(f"/appointments/{other['id']}"))["actions"] == ["complete", "message"]


def test_role_change_takes_effect_without_new_login(login):
    leitung, pfk = login("leitung"), login("pfk")
    rid = pfk.ok(pfk.get("/residents"))[0]["id"]
    assert pfk.patch(f"/residents/{rid}", {"room": "5"}).status_code == 200
    user_id = pfk.me["user"]["id"]
    leitung.ok(leitung.patch(f"/users/{user_id}", {"role": "pflege"}))
    # Dieselbe Sitzung, sofort weniger Rechte: Rolle und Admin-Status werden bei jeder Anfrage neu gelesen.
    assert pfk.patch(f"/residents/{rid}", {"room": "6"}).status_code == 403
    assert pfk.ok(pfk.get("/auth/me"))["user"]["role"] == "pflege"


def test_reversal_check_second_round():
    """Die vier Beispiele aus der zweiten Durchsicht und zwei harmlose Umformulierungen."""
    assert missing_check("Sie kann das Bett verlassen, aber sie isst im Bett nicht selbstständig.",
                         "Sie kann das Bett nicht verlassen, aber sie isst im Bett selbstständig.")["moved"] == ["nicht"]
    assert missing_check("Nachts ist sie im Zimmer orientiert. Tagsüber bewegt sie sich im Zimmer nicht sicher.",
                         "Nachts ist sie im Zimmer nicht orientiert. Tagsüber bewegt sie sich im Zimmer sicher.")["moved"] == ["nicht"]
    assert sorted(missing_check("Sie nimmt 1 von den Tabletten morgens und 2 am Abend.",
                                "Sie nimmt 2 von den Tabletten morgens und 1 am Abend.")["moved"]) == ["1", "2"]
    modal = missing_check("Sie muss ihre Tabletten vor dem Essen nehmen und will sich nur selbst waschen.",
                          "Sie will ihre Tabletten nach dem Essen nehmen und kann sich noch selbst waschen.")
    assert sorted(modal["dropped"]) == ["kann", "nach"] and sorted(modal["added"]) == ["muss", "nur", "vor"]
    clean = {"dropped": [], "added": [], "moved": [], "quotes": []}
    assert missing_check("Sie trinkt 2 bis 3 Gläser.", "Sie trinkt 2 Gläser, manchmal auch 3.") == clean
    assert missing_check("Vor 2 Wochen ist sie nachts gestürzt.", "Vor zwei Wochen ist sie nachts gestürzt.") == clean


def test_dashboard_respects_revocation(world):
    """Nach dem Widerruf: kein Termin in der Agenda der Praxis, keine Rückfrage, die man nicht beantworten kann."""
    pfk, arzt, mfa = world.pfk, world.arzt, world.mfa
    rid = world.res["Mustermann"]["id"]
    agenda = arzt.ok(arzt.get("/dashboard"))["agenda"]
    assert any(a["last_name"] == "Mustermann" for a in agenda)
    assert arzt.ok(arzt.get("/dashboard"))["stats"]["rx_waiting"] == 1
    seeded = next(r for r in mfa.ok(mfa.get("/rx")) if r["status"] == "requested")
    assert [t["kind"] for t in pfk.ok(pfk.get("/dashboard"))["tasks"]].count("reply") == 1
    consent = next(k for k in pfk.ok(pfk.get(f"/residents/{rid}"))["consents"] if k["org_id"] == world.prax_id)
    pfk.ok(pfk.post(f"/consents/{consent['id']}/revoke"))
    pfk.ok(pfk.patch(f"/residents/{rid}", {"room": "99"}))
    board = arzt.ok(arzt.get("/dashboard"))
    assert not any(a["last_name"] == "Mustermann" for a in board["agenda"])
    assert board["stats"]["rx_waiting"] == 0
    # Die Rückfrage der Praxis kann die Einrichtung nicht mehr beantworten – also keine Aufgabe mehr.
    assert "reply" not in [t["kind"] for t in pfk.ok(pfk.get("/dashboard"))["tasks"]]
    assert f"/rezepte/{seeded['id']}" not in [t["link"] for t in pfk.ok(pfk.get("/dashboard"))["tasks"]]


def test_reversal_check_third_round():
    clean = {"dropped": [], "added": [], "moved": [], "quotes": []}
    # Modalverben getauscht: Insulin vor dem Essen wird zu „kann nach dem Essen“
    assert missing_check("Sie kann das Insulin nach dem Essen spritzen und muss vor dem Essen ruhen.",
                         "Sie muss das Insulin vor dem Essen spritzen und kann nach dem Essen ruhen.")["moved"] == ["kann"]
    # Harmlose Umformulierungen, die vorher Alarm gaben
    assert missing_check("Alleine aufstehen kann sie nicht.", "Sie kann nicht alleine aufstehen.") == clean
    assert missing_check("Sie trinkt 1 Glas Wasser zum Frühstück.", "Sie trinkt ein Glas Wasser zum Frühstück.") == clean
    assert missing_check("Sie ist nicht desorientiert.", "Sie hat keine Orientierungsprobleme.") == clean


def test_sentence_split_from_real_dictations():
    from app.services.sis_logic import split_sentences
    # Abkürzungen nur als ganze Wörter: „festhält.“ beendet den Satz, obwohl „lt.“ eine Abkürzung ist
    assert split_sentences("Sie geht, wenn sie sich festhält. Sie hat Diabetes.") == [
        "Sie geht, wenn sie sich festhält.", "Sie hat Diabetes."]
    # Transkripte beginnen nach dem Punkt manchmal klein
    assert split_sentences("Er trinkt gut. ja, Kontakte möchte er kaum.") == [
        "Er trinkt gut.", "ja, Kontakte möchte er kaum."]
    # Initialen und Stationskürzel trennen nicht
    assert split_sentences("Frau M. geht allein. Bew. sagt nichts.") == ["Frau M. geht allein.", "Bew. sagt nichts."]


def test_own_words_go_to_field_b():
    """Ein-STEP 3.0: Äußerungen der Person (oder der Angehörigen) im Originalton gehören in Feld B."""
    from app.services.sis_logic import CLASSIFY_SYSTEM, classify_rule
    assert classify_rule("Er sagt ganz klar: „Ich habe einfach Angst, dass ich wieder hinfalle.“") == "b"
    assert classify_rule("Sie erzählt: „Ich bekomme so schnell keine Luft mehr.“") == "b"
    assert classify_rule("Im Zimmer geht sie mit dem Rollator.") == "tf2"
    assert "gehören in B – auch wenn sie ein Themenfeld betreffen" in CLASSIFY_SYSTEM
