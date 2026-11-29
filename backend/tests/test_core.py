from __future__ import annotations

from app import audit, db
from conftest import PASSWORD, Api


def test_demo_accounts_listed(login):
    info = Api().c.get("/api/public").json()
    assert info["demo"] is True
    names = {a["username"] for a in info["accounts"]}
    assert {"pfk", "azubi", "leitung", "arzt", "mfa", "apotheke"} <= names


def test_login_me_logout(login):
    api = login("pfk")
    me = api.ok(api.get("/auth/me"))
    assert me["user"]["role"] == "pfk" and me["org"]["type"] == "facility"
    api.ok(api.post("/auth/logout"))
    assert api.get("/auth/me").status_code == 401


def test_wrong_password_then_lockout(login):
    api = Api()
    for _ in range(5):
        assert api.post("/auth/login", {"username": "pfk", "password": "falsch"}).status_code == 401
    assert api.post("/auth/login", {"username": "pfk", "password": PASSWORD}).status_code == 429
    # Anderes Konto ist nicht betroffen.
    assert api.post("/auth/login", {"username": "arzt", "password": PASSWORD}).status_code == 200


def test_unknown_user_is_plain_401(login):
    assert Api().post("/auth/login", {"username": "niemand", "password": "x"}).status_code == 401


def test_write_without_protection_header_is_refused(login):
    api = login("pfk")
    r = api.c.post("/api/auth/logout", headers={"X-Stafette-Request": "0"})
    assert r.status_code == 403
    assert api.get("/auth/me").status_code == 200  # weiterhin angemeldet


def test_everything_needs_a_session(fresh):
    api = Api()
    for path in ("/residents", "/rx", "/appointments", "/dashboard", "/audit", "/system", "/partners", "/users"):
        assert api.get(path).status_code == 401, path


def test_security_headers(login):
    r = Api().c.get("/api/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert r.headers["cache-control"] == "no-store"


def test_team_management(login):
    leitung, pfk = login("leitung"), login("pfk")
    assert pfk.get("/users").status_code == 403
    assert leitung.post("/users", {"username": "neu", "display_name": "Neue Kraft", "role": "arzt",
                                   "password": "lang-genug-123"}).status_code == 422  # Rolle passt nicht zur Einrichtung
    assert leitung.post("/users", {"username": "neu", "display_name": "Neue Kraft", "role": "pfk",
                                   "password": "kurz"}).status_code == 422
    user = leitung.ok(leitung.post("/users", {"username": "neu", "display_name": "Neue Kraft", "role": "pfk",
                                              "password": "lang-genug-123"}))
    assert leitung.post("/users", {"username": "NEU", "display_name": "Doppelt", "role": "pfk",
                                   "password": "lang-genug-123"}).status_code == 409
    neu = Api("neu", "lang-genug-123")
    assert neu.me["user"]["role"] == "pfk"
    leitung.ok(leitung.patch(f"/users/{user['id']}", {"active": False}))
    assert neu.get("/auth/me").status_code == 401  # Sitzung endet sofort
    # Das letzte Administrationskonto lässt sich nicht entfernen.
    me = leitung.me["user"]["id"]
    assert leitung.patch(f"/users/{me}", {"is_admin": False}).status_code == 409


def test_password_change(login):
    api = login("pta")
    assert api.post("/auth/password", {"old_password": "falsch", "new_password": "neues-kennwort-1"}).status_code == 403
    assert api.post("/auth/password", {"old_password": PASSWORD, "new_password": "kurz"}).status_code == 422
    api.ok(api.post("/auth/password", {"old_password": PASSWORD, "new_password": "neues-kennwort-1"}))
    assert Api().post("/auth/login", {"username": "pta", "password": PASSWORD}).status_code == 401
    assert Api("pta", "neues-kennwort-1").me["user"]["username"] == "pta"


def test_register_and_connect_by_invite(login):
    leitung = login("leitung")
    code = leitung.ok(leitung.post("/invites"))["code"]
    anon = Api()
    body = {"org": {"type": "pharmacy", "name": "Neue Apotheke", "city": "Musterstadt"}, "username": "neueapo",
            "display_name": "Nora Neu", "password": "ein-langes-kennwort", "invite_code": f"{code[:4]}-{code[4:]}".lower()}
    anon.ok(anon.post("/auth/register", body))
    neu = Api("neueapo", "ein-langes-kennwort")
    assert neu.me["user"]["is_admin"] == 1 and neu.me["user"]["role"] == "apotheker"
    assert [f["name"] for f in neu.ok(neu.get("/partners"))["facilities"]] == ["Seniorenzentrum Lindenhof"]
    assert "Neue Apotheke" in [p["name"] for p in leitung.ok(leitung.get("/partners"))["partners"]]
    # Ein Code gilt nur einmal.
    body2 = {**body, "username": "nochmal", "org": {"type": "practice", "name": "Zweite Praxis"}}
    assert anon.post("/auth/register", body2).status_code == 422
    # Praxis und Apotheke lassen sich nicht direkt verknüpfen.
    arzt = login("arzt")
    code2 = neu.ok(neu.post("/invites"))["code"]
    assert arzt.post("/partners/connect", {"code": code2}).status_code == 422


def test_partner_views_and_direct_route(login):
    arzt, apo, markt = login("arzt"), login("apotheke"), login("markt")
    view = arzt.ok(arzt.get("/partners"))
    counterparts = {p["name"]: p for p in view["counterparts"]}
    assert counterparts["Linden-Apotheke"]["direct"] is True
    assert counterparts["Markt-Apotheke"]["direct"] is False
    arzt.ok(arzt.put("/direct-routes", {"org_id": counterparts["Markt-Apotheke"]["id"], "active": True}))
    practices = {p["name"]: p for p in markt.ok(markt.get("/partners"))["counterparts"]}
    assert practices["Hausarztpraxis Dr. Brandt"]["direct"] is True
    # Nur Administrator*innen dürfen die Absprache ändern.
    pta = login("pta")
    assert pta.put("/direct-routes", {"org_id": practices["Hausarztpraxis Dr. Brandt"]["id"], "active": False}).status_code == 403
    assert apo.put("/direct-routes", {"org_id": "gibt-es-nicht", "active": True}).status_code == 422


def test_supply_contract_only_for_pharmacies(world):
    leitung = world.leitung
    assert leitung.patch(f"/partners/{world.prax_id}", {"supply_contract": True}).status_code == 422
    leitung.ok(leitung.patch(f"/partners/{world.markt_id}", {"supply_contract": True}))
    assert world.pfk.patch(f"/partners/{world.markt_id}", {"supply_contract": False}).status_code == 403


def test_audit_chain_detects_tampering(login):
    api = login("leitung")
    assert api.ok(api.get("/audit/verify"))["ok"] is True
    assert len(api.ok(api.get("/audit"))) > 5
    with db.tx() as c:
        row = c.execute("SELECT id FROM audit ORDER BY id LIMIT 1 OFFSET 3").fetchone()
        c.execute("UPDATE audit SET summary = 'manipuliert' WHERE id = ?", (row["id"],))
    result = api.ok(api.get("/audit/verify"))
    assert result["ok"] is False and result["broken_at"] == row["id"]
    with db.ro() as c:
        assert audit.verify(c)["ok"] is False


def test_audit_is_scoped_to_participants(login):
    markt = login("markt")
    # Die Markt-Apotheke war an keinem Vorgang beteiligt und sieht nur ihre eigene Anmeldung.
    actions = {e["action"] for e in markt.ok(markt.get("/audit"))}
    assert actions == {"auth.login"}


def test_unknown_api_path_and_missing_frontend(login):
    api = Api()
    assert api.get("/gibt-es-nicht").status_code == 404
    r = api.c.get("/")
    assert r.status_code == 200 and "Oberfläche ist noch nicht gebaut" in r.text


def test_validation_errors_are_readable(login):
    api = login("pfk")
    r = api.post("/residents", {"first_name": "", "last_name": "X"})
    assert r.status_code == 422 and r.json()["detail"].startswith("Eingabe unvollständig")
