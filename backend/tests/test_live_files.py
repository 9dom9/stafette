"""Anhänge an Rückfragen und Live-Hinweise."""
from __future__ import annotations

import asyncio
import datetime as dt
import json

import pytest

from app import db, realtime
from app.config import settings
from app.routers import files
from app.security import COOKIE, session_alive, token_hash

PDF = b"%PDF-1.4\n% erfundenes Test-PDF\n1 0 obj << >> endobj\ntrailer << >>\n%%EOF\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def _upload(api, entity, entity_id, name="Medikationsplan.pdf", data=PDF):
    return api.c.post("/api/attachments", data={"entity": entity, "entity_id": entity_id},
                      files={"file": (name, data, "application/octet-stream")})


def _requested(world):
    return next(r for r in world.pfk.ok(world.pfk.get("/rx")) if r["status"] == "requested")


@pytest.fixture(autouse=True)
def _clean_realtime():
    yield
    realtime.set_loop(None)
    with realtime._lock:
        realtime._subs.clear()


# ------------------------------------------------------------------ Anhänge

def test_attachment_goes_only_to_sender_and_recipient(world):
    pfk, arzt, mfa, apo = world.pfk, world.arzt, world.mfa, world.apo
    rx = _requested(world)
    att = pfk.ok(_upload(pfk, "rx", rx["id"], name="Plan Frau M. (neu).pdf"))
    assert att["mime_type"] == "application/pdf" and att["size_bytes"] == len(PDF)

    # Nur Anhang, ohne Text, ist erlaubt.
    detail = pfk.ok(pfk.post(f"/rx/{rx['id']}/messages", {"to_org": world.prax_id, "attachment_ids": [att["id"]]}))
    sent = detail["messages"][-1]
    assert sent["text"] == "" and sent["attachments"][0]["filename"] == "Plan Frau M. (neu).pdf"

    for who in (arzt, mfa):
        r = who.get(f"/attachments/{att['id']}")
        assert r.status_code == 200 and r.content == PDF
        assert r.headers["content-type"] == "application/pdf"
        assert r.headers["content-disposition"].startswith("attachment;")
        assert r.headers["x-content-type-options"] == "nosniff"

    # Die Apotheke ist beteiligt, aber nicht an dieser Rückfrage.
    items = arzt.ok(arzt.get(f"/rx/{rx['id']}"))["items"]
    arzt.ok(arzt.post(f"/rx/{rx['id']}/decide", {"items": [{"id": i["id"], "decision": "issued"} for i in items]}))
    assert apo.get(f"/attachments/{att['id']}").status_code == 404
    assert all(not m["attachments"] for m in apo.ok(apo.get(f"/rx/{rx['id']}"))["messages"])

    # Öffnen steht im Protokoll – ohne Dateinamen.
    events = [e for e in pfk.ok(pfk.get(f"/rx/{rx['id']}"))["events"] if e["action"] == "rx.attachment_open"]
    assert len(events) == 2 and all("Plan" not in e["summary"] for e in events)
    assert any(e["summary"].endswith("mit Anhang") for e in pfk.ok(pfk.get(f"/rx/{rx['id']}"))["events"])


def test_attachment_checks(world):
    pfk, arzt, markt = world.pfk, world.arzt, world.markt
    rx = _requested(world)
    assert _upload(pfk, "rx", rx["id"], name="virus.exe").status_code == 422
    assert _upload(pfk, "rx", rx["id"], name="bild.svg", data=b"<svg/>").status_code == 422
    assert _upload(pfk, "rx", rx["id"], name="falsch.pdf", data=PNG).status_code == 422   # Endung lügt
    assert _upload(pfk, "rx", rx["id"], name="leer.pdf", data=b"").status_code == 422
    assert _upload(pfk, "rx", rx["id"], name="foto.png", data=PNG).status_code == 200
    assert _upload(markt, "rx", rx["id"]).status_code == 404                               # sieht den Vorgang nicht
    assert _upload(pfk, "resident", world.res["Mustermann"]["id"]).status_code == 422
    old = settings.max_attachment_mb
    settings.max_attachment_mb = 1
    try:
        assert _upload(pfk, "rx", rx["id"], data=PDF + b"0" * (1024 * 1024)).status_code == 413
    finally:
        settings.max_attachment_mb = old
    assert not [p for p in files.folder().iterdir() if p.stat().st_size > 1024 * 1024]   # nichts liegen geblieben

    # Fremde, schon verschickte oder für einen anderen Vorgang geladene Anhänge lassen sich nicht anhängen.
    mine = pfk.ok(_upload(pfk, "rx", rx["id"]))
    assert arzt.post(f"/rx/{rx['id']}/messages", {"to_org": pfk.org_id, "attachment_ids": [mine["id"]]}).status_code == 422
    appt = next(a for a in pfk.ok(pfk.get("/appointments")) if a["status"] == "confirmed")
    r = pfk.post(f"/appointments/{appt['id']}/messages", {"text": "x", "attachment_ids": [mine["id"]]})
    assert r.status_code == 422 and "Anhang" in r.json()["detail"]                # anderer Vorgang
    pfk.ok(pfk.post(f"/rx/{rx['id']}/messages", {"to_org": world.prax_id, "text": "Anbei", "attachment_ids": [mine["id"]]}))
    assert pfk.post(f"/rx/{rx['id']}/messages", {"to_org": world.prax_id, "attachment_ids": [mine["id"]]}).status_code == 422
    assert pfk.post(f"/rx/{rx['id']}/messages", {"to_org": world.prax_id, "text": " "}).status_code == 422
    assert pfk.get("/attachments/gibtesnicht").status_code == 404


def test_revocation_locks_attachments_for_the_partner(world):
    pfk, arzt = world.pfk, world.arzt
    rx = _requested(world)
    att = pfk.ok(_upload(pfk, "rx", rx["id"]))
    pfk.ok(pfk.post(f"/rx/{rx['id']}/messages", {"to_org": world.prax_id, "text": "Bitte ansehen",
                                                  "attachment_ids": [att["id"]]}))
    assert arzt.get(f"/attachments/{att['id']}").status_code == 200
    rid = pfk.ok(pfk.get(f"/rx/{rx['id']}"))["resident"]["id"]
    consent = next(k for k in pfk.ok(pfk.get(f"/residents/{rid}"))["consents"] if k["org_id"] == world.prax_id)
    pfk.ok(pfk.post(f"/consents/{consent['id']}/revoke"))
    assert arzt.get(f"/attachments/{att['id']}").status_code == 409
    assert _upload(arzt, "rx", rx["id"]).status_code == 409
    assert pfk.get(f"/attachments/{att['id']}").status_code == 200   # die Einrichtung behält ihre Unterlagen


def test_appointment_attachments(world):
    pfk, arzt = world.pfk, world.arzt
    appt = next(a for a in pfk.ok(pfk.get("/appointments")) if a["status"] == "confirmed")
    att = arzt.ok(_upload(arzt, "appt", appt["id"], name="Arztbrief.jpg", data=b"\xff\xd8\xff\xe0" + b"\x00" * 32))
    assert att["mime_type"] == "image/jpeg"
    detail = arzt.ok(arzt.post(f"/appointments/{appt['id']}/messages", {"text": "Befund anbei",
                                                                       "attachment_ids": [att["id"]]}))
    assert detail["messages"][-1]["attachments"][0]["id"] == att["id"]
    assert pfk.get(f"/attachments/{att['id']}").status_code == 200
    pfk.ok(pfk.post(f"/appointments/{appt['id']}/cancel", {"reason": "Bewohnerin im Krankenhaus."}))
    assert _upload(arzt, "appt", appt["id"]).status_code == 409                    # abgesagt: keine Rückfragen mehr
    assert pfk.get(f"/attachments/{att['id']}").status_code == 200                 # Verschicktes bleibt lesbar


def test_pending_uploads_are_limited_discarded_and_cleaned(world):
    pfk = world.pfk
    rx = _requested(world)
    ids = [pfk.ok(_upload(pfk, "rx", rx["id"]))["id"] for _ in range(files.MAX_PENDING)]
    assert _upload(pfk, "rx", rx["id"]).status_code == 429
    assert world.leitung.delete(f"/attachments/{ids[0]}").status_code == 404   # nur die eigene Person
    pfk.ok(pfk.delete(f"/attachments/{ids[0]}"))
    stale = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=files.PENDING_HOURS + 1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    with db.tx() as c:
        c.execute("UPDATE attachments SET created_at = ? WHERE id = ?", (stale, ids[1]))
        name = c.execute("SELECT storage_name FROM attachments WHERE id = ?", (ids[1],)).fetchone()["storage_name"]
    pfk.ok(_upload(pfk, "rx", rx["id"]))
    with db.ro() as c:
        assert c.execute("SELECT 1 FROM attachments WHERE id IN (?, ?)", (ids[0], ids[1])).fetchone() is None
    assert not (files.folder() / name).exists()


# --------------------------------------------------------------- Live-Hinweise

def _drain(sub) -> list[dict]:
    out = []
    while not sub.queue.empty():
        item = sub.queue.get_nowait()
        if item is not realtime._CLOSE:
            out.append(json.loads(item.split("data: ", 1)[1]))
    return out


def test_live_notices_reach_exactly_the_parties(world):
    pfk, arzt = world.pfk, world.arzt
    rx = _requested(world)

    async def scenario():
        realtime.set_loop(asyncio.get_running_loop())
        facility = realtime.subscribe(pfk.org_id, "u1", "t1")
        practice = realtime.subscribe(world.prax_id, "u2", "t2")
        pharmacy = realtime.subscribe(world.apo_id, "u3", "t3")
        await asyncio.to_thread(pfk.post, f"/rx/{rx['id']}/messages",
                                {"to_org": world.prax_id, "text": "Frau Mustermann hat Schmerzen"})
        # Abgelehnt (keine Einwilligung) → kein Hinweis.
        await asyncio.to_thread(arzt.post, f"/rx/{rx['id']}/messages", {"to_org": world.apo_id, "text": "x"})
        await asyncio.sleep(0.05)
        return _drain(facility), _drain(practice), _drain(pharmacy)

    facility, practice, pharmacy = asyncio.run(scenario())
    expected = {"entity": "rx", "id": rx["id"], "party": "facility", "by": pfk.me["user"]["id"]}
    assert facility == [expected] and practice == [expected] and pharmacy == []
    assert "Mustermann" not in json.dumps(practice)   # nur Art und ID, kein Inhalt


def test_logout_and_expiry_end_the_stream(world):
    pfk = world.pfk
    th = token_hash(pfk.c.cookies.get(COOKIE))
    assert session_alive(th, pfk.me["user"]["id"])

    async def scenario():
        realtime.set_loop(asyncio.get_running_loop())
        sub = realtime.subscribe(pfk.org_id, pfk.me["user"]["id"], th)

        async def no():
            return False

        async def yes():
            return True

        gen = realtime.stream(sub, no, yes)
        first = await gen.__anext__()
        await asyncio.to_thread(pfk.post, "/auth/logout")
        last = await asyncio.wait_for(gen.__anext__(), 2)
        with pytest.raises(StopAsyncIteration):
            await gen.__anext__()
        return first, last

    first, last = asyncio.run(scenario())
    assert "event: ready" in first and last.startswith("event: ended")
    assert realtime.count() == 0
    assert not session_alive(th, pfk.me["user"]["id"])

    async def expired():
        realtime.set_loop(asyncio.get_running_loop())
        sub = realtime.subscribe("org", "user", "tok")

        async def no():
            return False

        old = realtime.KEEPALIVE_SECONDS, realtime.CHECK_SECONDS
        realtime.KEEPALIVE_SECONDS, realtime.CHECK_SECONDS = 0.01, 0
        try:
            return [frame async for frame in realtime.stream(sub, no, no)]
        finally:
            realtime.KEEPALIVE_SECONDS, realtime.CHECK_SECONDS = old

    frames = asyncio.run(expired())
    assert frames[-1].startswith("event: ended") and len(frames) == 2


def test_stream_needs_login_and_has_a_limit(world, login):
    assert login().get("/events").status_code == 401
    pfk = world.pfk
    th = token_hash(pfk.c.cookies.get(COOKIE))
    for _ in range(realtime.MAX_PER_SESSION):
        realtime.subscribe(pfk.org_id, pfk.me["user"]["id"], th)
    assert pfk.get("/events").status_code == 429
