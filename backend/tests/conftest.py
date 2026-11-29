"""Testaufbau: eigene Datenbank in einem Temp-Ordner, kein Sprachmodell erreichbar."""
from __future__ import annotations

import json
import os
import pathlib
import re
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

_TMP = tempfile.mkdtemp(prefix="stafette-test-")
os.environ["STAFETTE_DATA_DIR"] = _TMP
os.environ["STAFETTE_DB_PATH"] = str(pathlib.Path(_TMP) / "test.db")
os.environ["STAFETTE_STATIC_DIR"] = str(pathlib.Path(_TMP) / "no-frontend")
os.environ["STAFETTE_DEMO"] = "1"
os.environ["STAFETTE_OLLAMA_URL"] = "http://127.0.0.1:9"  # dort lauscht niemand
os.environ["STAFETTE_SCRYPT_P"] = "2"  # Tests sollen nicht an der Kennwortprüfung hängen
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import db, security  # noqa: E402
from app.config import settings  # noqa: E402
from app.main import app  # noqa: E402
from app.seed import seed_if_empty  # noqa: E402

PASSWORD = settings.demo_password


class Api:
    """Ein angemeldeter Browser."""

    def __init__(self, username: str | None = None, password: str = PASSWORD):
        self.c = TestClient(app, headers={"X-Stafette-Request": "1"})
        self.me = None
        if username:
            r = self.c.post("/api/auth/login", json={"username": username, "password": password})
            assert r.status_code == 200, r.text
            self.me = r.json()

    @property
    def org_id(self) -> str:
        return self.me["org"]["id"]

    def get(self, path, **kw):
        return self.c.get("/api" + path, **kw)

    def post(self, path, json=None, **kw):
        return self.c.post("/api" + path, json=json, **kw)

    def patch(self, path, json=None, **kw):
        return self.c.patch("/api" + path, json=json, **kw)

    def put(self, path, json=None, **kw):
        return self.c.put("/api" + path, json=json, **kw)

    def delete(self, path, **kw):
        return self.c.delete("/api" + path, **kw)

    def ok(self, response, status: int = 200):
        assert response.status_code == status, f"{response.status_code}: {response.text}"
        return response.json()


@pytest.fixture()
def fresh():
    for suffix in ("", "-wal", "-shm"):
        path = pathlib.Path(str(settings.db_path) + suffix)
        if path.exists():
            path.unlink()
    db.init_db()
    seed_if_empty()
    security.reset_login_limits()
    yield


@pytest.fixture()
def login(fresh):
    return Api


@pytest.fixture()
def world(login):
    """Die Demo-Welt mit den wichtigsten Konten und IDs."""
    pfk, azubi, leitung = login("pfk"), login("azubi"), login("leitung")
    arzt, mfa, neuro = login("arzt"), login("mfa"), login("neuro")
    apo, pta, markt = login("apotheke"), login("pta"), login("markt")
    residents = {r["last_name"]: r for r in pfk.ok(pfk.get("/residents"))}
    partners = {p["name"]: p for p in pfk.ok(pfk.get("/partners"))["partners"]}

    class World:
        pass

    w = World()
    w.pfk, w.azubi, w.leitung, w.arzt, w.mfa, w.neuro = pfk, azubi, leitung, arzt, mfa, neuro
    w.apo, w.pta, w.markt = apo, pta, markt
    w.res = residents
    w.partners = partners
    w.prax_id = partners["Hausarztpraxis Dr. Brandt"]["id"]
    w.neuro_id = partners["Neurologie Dr. Yilmaz"]["id"]
    w.apo_id = partners["Linden-Apotheke"]["id"]
    w.markt_id = partners["Markt-Apotheke"]["id"]

    def meds(last_name: str) -> dict:
        rid = residents[last_name]["id"]
        return {m["name"]: m for m in pfk.ok(pfk.get(f"/residents/{rid}/medications"))}

    w.meds = meds
    return w


# ------------------------------------------------------ nachgebautes Ollama

class _FakeOllama(BaseHTTPRequestHandler):
    def log_message(self, *args):  # ruhig bleiben
        pass

    def _send(self, payload: dict, status: int = 200) -> None:
        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/api/tags":
            self._send({"models": [{"name": "qwen2.5:7b"}]})
        else:
            self._send({}, 404)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.seen.append(body)
        user = body["messages"][1]["content"]
        if "format" in body:
            numbers = [int(n) for n in re.findall(r"^(\d+)\. ", user, re.M)]
            rows = [{"nr": n, "feld": "B" if n == 2 else "TF2"} for n in numbers[:-1]]  # letzten Satz „vergessen“
            rows.append({"nr": 999, "feld": "TF1"})        # Nummer, die es nicht gibt
            rows.append({"nr": numbers[0], "feld": "TF9"})  # Feld, das es nicht gibt
            content = json.dumps({"zuordnung": rows})
        else:
            content = self.server.reply
        self._send({"message": {"role": "assistant", "content": content}, "done": True})


@pytest.fixture()
def fake_ollama():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _FakeOllama)
    server.seen = []
    server.reply = "Sie geht mit dem Rollator."
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    old = settings.ollama_url
    settings.ollama_url = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        yield server
    finally:
        settings.ollama_url = old
        server.shutdown()
        server.server_close()
