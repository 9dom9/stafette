from __future__ import annotations

import io

from app.seed import DEMO_NOTE
from app.services import sis_logic, stt
from app.services.sis_logic import classify_rule, grounding_check, split_sentences


# ------------------------------------------------------------ reine Logik

def test_split_sentences_keeps_abbreviations_and_dates():
    text = ("Frau M. geht ca. 20 Meter mit dem Rollator, z. B. zum Speisesaal. Am 3. Mai war Dr. Brandt da! "
            "Sie sagt: „Mir geht es gut.“ Blutzucker 7.8 mmol.\nNeue Zeile ohne Punkt")
    parts = split_sentences(text)
    assert parts == [
        "Frau M. geht ca. 20 Meter mit dem Rollator, z. B. zum Speisesaal.",
        "Am 3. Mai war Dr. Brandt da!",
        "Sie sagt: „Mir geht es gut.“",
        "Blutzucker 7.8 mmol.",
        "Neue Zeile ohne Punkt",
    ]
    assert split_sentences("   \n ") == []
    assert split_sentences("... !!! 123") == []


def test_rules_sort_the_demo_note_sensibly():
    labels = {s: classify_rule(s) for s in split_sentences(DEMO_NOTE)}
    by_start = {s.split()[0] + " " + s.split()[1]: f for s, f in labels.items()}
    assert by_start["Gespräch mit"] == "x"
    assert by_start["Sie sagt:"] == "b"
    assert by_start["Zeitlich ist"] == "tf1"
    assert by_start["Sie trägt"] == "tf1"
    assert by_start["Im Zimmer"] == "tf2"
    assert by_start["Vor zwei"] == "tf2"
    assert by_start["Den Blutzucker"] == "tf3"
    assert by_start["Über Schmerzen"] == "tf3"
    assert by_start["Beim Waschen"] == "tf4"
    assert by_start["Sie isst"] == "tf4"
    assert by_start["Die Tochter"] == "tf5"
    assert by_start["Am Singkreis"] == "tf5"
    assert by_start["Ihr eigener"] == "tf6"


def test_grounding_check_flags_only_what_was_added():
    source = "Im Zimmer geht sie mit dem Rollator. Vor 2 Wochen ist sie nachts gestürzt."
    assert grounding_check("Sie geht im Zimmer mit dem Rollator. Vor 2 Wochen stürzte sie nachts.", source) == []
    flagged = grounding_check("Sie geht sicher mit dem Rollator und ist vor 3 Wochen nicht gestürzt.", source)
    assert flagged == ["sicher", "3", "nicht"]


def test_risk_hits_are_plain_text_search():
    hits = sis_logic.risk_hits({"tf2": "Vor zwei Wochen gestürzt. Geht mit Rollator.", "tf4": "Trinkt aber wenig."})
    assert [h["field"] for h in hits["sturz"]] == ["tf2"]
    assert [h["text"] for h in hits["ernaehrung"]] == ["Trinkt aber wenig."]
    assert hits["schmerz"] == []


def test_matrix_cleaning_and_counting():
    matrix = sis_logic.clean_matrix({"tf1": {"sturz": {"v": "ja"}}, "tf2": {"sturz": {"v": "ja", "w": True}},
                                     "tf3": {"schmerz": {"v": "nein", "w": True}}, "xx": {"sturz": {"v": "ja"}},
                                     "tf4": {"sturz": {"v": "vielleicht"}}})
    assert matrix["tf2"]["sturz"] == {"v": "ja", "w": True}
    assert matrix["tf3"]["schmerz"] == {"v": "nein", "w": None}
    assert matrix["tf4"]["sturz"] == {"v": None, "w": None}
    # 30 Felder, zwei vollständig; „ja“ ohne Angabe zur weiteren Einschätzung zählt als offen.
    assert sis_logic.matrix_open(matrix) == 28


# ---------------------------------------------------- Ablauf über die API

def _erika(world):
    return world.res["Mustermann"]["id"]


def _full_matrix(yes=()):
    matrix = sis_logic.empty_matrix()
    for row in sis_logic.MATRIX_ROWS:
        for risk in sis_logic.RISKS:
            matrix[row][risk] = {"v": "nein", "w": None}
    for row, risk in yes:
        matrix[row][risk] = {"v": "ja", "w": True}
    return matrix


def test_full_flow_without_language_model(world):
    pfk, azubi, rid = world.pfk, world.azubi, _erika(world)
    notes = azubi.ok(azubi.get(f"/residents/{rid}/notes"))
    assert len(notes) == 1 and notes[0]["status"] == "new" and notes[0]["author_name"] == "Luca Ferri"
    note_id = notes[0]["id"]

    # Ohne Zuordnung lässt sich nichts übernehmen.
    draft = azubi.ok(azubi.post(f"/residents/{rid}/sis/draft"))
    assert draft["version"] == 1 and draft["status"] == "draft"
    assert azubi.post(f"/sis/{draft['id']}/apply-note", {"note_id": note_id}).status_code == 409

    result = azubi.ok(azubi.post(f"/notes/{note_id}/classify"))
    assert result["engine"] == "rules" and "nicht erreichbar" in result["hint"]
    segments = result["note"]["segments"]
    assert all(s["field"] and s["by"] == "rules" for s in segments)

    # Die Pflegekraft korrigiert eine Zuordnung von Hand.
    first = segments[0]
    assert first["field"] == "x"
    patched = azubi.ok(azubi.patch(f"/notes/{note_id}", {"segments": [{"i": 0, "field": "tf6"}]}))
    assert patched["segments"][0] == {**first, "field": "tf6", "by": "manual"}
    azubi.ok(azubi.patch(f"/notes/{note_id}", {"segments": [{"i": 0, "field": "x"}]}))

    sis = azubi.ok(azubi.post(f"/sis/{draft['id']}/apply-note", {"note_id": note_id}))
    assert "Rollator" in sis["fields"]["tf2"] and "gestürzt" in sis["fields"]["tf2"]
    assert sis["fields"]["b"].startswith("Sie sagt: Ich möchte")
    assert all(src["note_id"] == note_id for src in sis["sources"]["tf2"])
    assert not any(sis["reviewed"].values())
    # Übernommene Notizen sind gesperrt und nicht doppelt verwendbar.
    assert azubi.post(f"/sis/{draft['id']}/apply-note", {"note_id": note_id}).status_code == 409
    assert azubi.patch(f"/notes/{note_id}", {"transcript": "anders"}).status_code == 409
    assert azubi.delete(f"/notes/{note_id}").status_code == 409

    check = azubi.ok(azubi.get(f"/sis/{draft['id']}/check"))
    codes = [i["code"] for i in check["items"]]
    assert check["ready"] is False and {"talk_date", "talk_with", "unreviewed", "matrix", "risk_text"} <= set(codes)
    risks = {i["extra"]["risk"] for i in check["items"] if i["code"] == "risk_text"}
    assert risks == {"sturz", "schmerz", "ernaehrung"}

    # Auszubildende dürfen Text bearbeiten, aber weder prüfen noch einschätzen noch freigeben.
    azubi.ok(azubi.patch(f"/sis/{draft['id']}", {"talk_date": "2026-01-10", "talk_with": "Frau Mustermann"}))
    assert azubi.patch(f"/sis/{draft['id']}", {"reviewed": {"tf2": True}}).status_code == 403
    assert azubi.patch(f"/sis/{draft['id']}", {"matrix": _full_matrix()}).status_code == 403
    assert azubi.post(f"/sis/{draft['id']}/approve").status_code == 403

    blocked = pfk.post(f"/sis/{draft['id']}/approve")
    assert blocked.status_code == 409 and "Freigabe noch nicht möglich" in blocked.json()["detail"]

    reviewed = {f: True for f in sis_logic.FIELDS}
    sis = pfk.ok(pfk.patch(f"/sis/{draft['id']}", {"reviewed": reviewed, "matrix": _full_matrix([("tf2", "sturz")])}))
    assert all(sis["reviewed"].values())
    # Wer Text ändert, muss neu prüfen.
    sis = pfk.ok(pfk.patch(f"/sis/{draft['id']}", {"fields": {"tf5": sis["fields"]["tf5"] + " Telefoniert abends mit dem Sohn."}}))
    assert sis["reviewed"]["tf5"] is False and sis["reviewed"]["tf2"] is True
    assert pfk.post(f"/sis/{draft['id']}/approve").status_code == 409
    pfk.ok(pfk.patch(f"/sis/{draft['id']}", {"reviewed": {"tf5": True}}))

    check = pfk.ok(pfk.get(f"/sis/{draft['id']}/check"))
    assert check["ready"] is True
    assert {i["extra"]["risk"] for i in check["items"] if i["code"] == "risk_text"} == {"schmerz", "ernaehrung"}

    approved = pfk.ok(pfk.post(f"/sis/{draft['id']}/approve"))
    assert approved["status"] == "approved" and approved["approved_by_name"] == "Anna Keller"
    assert pfk.patch(f"/sis/{draft['id']}", {"talk_with": "x"}).status_code == 409
    assert pfk.delete(f"/sis/{draft['id']}").status_code == 409

    # Fortschreibung: neue Fassung übernimmt den Inhalt, ist aber wieder ungeprüft.
    v2 = pfk.ok(pfk.post(f"/residents/{rid}/sis/draft"))
    assert v2["version"] == 2 and v2["fields"]["tf2"] == approved["fields"]["tf2"]
    assert not any(v2["reviewed"].values()) and v2["matrix"]["tf2"]["sturz"]["v"] == "ja"
    overview = pfk.ok(pfk.get(f"/residents/{rid}/sis"))
    assert overview["draft"]["id"] == v2["id"] and overview["approved"]["id"] == draft["id"]
    assert [v["version"] for v in overview["versions"]] == [2, 1]


def test_discarding_a_draft_frees_its_notes(world):
    pfk, rid = world.pfk, _erika(world)
    note_id = pfk.ok(pfk.get(f"/residents/{rid}/notes"))[0]["id"]
    pfk.ok(pfk.post(f"/notes/{note_id}/classify"))
    draft = pfk.ok(pfk.post(f"/residents/{rid}/sis/draft"))
    pfk.ok(pfk.post(f"/sis/{draft['id']}/apply-note", {"note_id": note_id}))
    assert world.azubi.delete(f"/sis/{draft['id']}").status_code == 403
    pfk.ok(pfk.delete(f"/sis/{draft['id']}"))
    note = pfk.ok(pfk.get(f"/residents/{rid}/notes"))[0]
    assert note["status"] == "classified" and note["used_in_sis"] is None
    assert pfk.ok(pfk.get(f"/residents/{rid}/sis"))["draft"] is None


def test_note_editing_resets_classification(world):
    azubi, rid = world.azubi, _erika(world)
    note = azubi.ok(azubi.post(f"/residents/{rid}/notes", {"transcript": "Sie geht mit dem Rollator. Die Tochter kommt sonntags.",
                                                          "source": "recording", "duration_s": 12.5,
                                                          "stt_engine": "faster-whisper"}))
    assert [s["text"] for s in note["segments"]] == ["Sie geht mit dem Rollator.", "Die Tochter kommt sonntags."]
    azubi.ok(azubi.post(f"/notes/{note['id']}/classify"))
    changed = azubi.ok(azubi.patch(f"/notes/{note['id']}", {"transcript": "Sie geht mit dem Rollstuhl."}))
    assert changed["status"] == "new" and changed["segments"][0]["field"] is None
    assert azubi.post(f"/residents/{rid}/notes", {"transcript": "...", "source": "text"}).status_code == 422
    # Fremde Notizen löscht nur eine Pflegefachkraft.
    mine = world.pfk.ok(world.pfk.post(f"/residents/{rid}/notes", {"transcript": "Ein Satz.", "source": "text"}))
    assert azubi.delete(f"/notes/{mine['id']}").status_code == 403
    world.pfk.ok(world.pfk.delete(f"/notes/{note['id']}"))


def test_language_model_only_sorts_and_gaps_are_filled(world, fake_ollama):
    pfk, rid = world.pfk, _erika(world)
    note_id = pfk.ok(pfk.get(f"/residents/{rid}/notes"))[0]["id"]
    result = pfk.ok(pfk.post(f"/notes/{note_id}/classify"))
    segments = result["note"]["segments"]
    assert result["engine"] == "llm" and result["model"] == "qwen2.5:7b"
    assert segments[1]["field"] == "b" and segments[1]["by"] == "llm"
    assert segments[0]["field"] == "tf2" and segments[0]["by"] == "llm"   # unbekanntes Feld „TF9“ wurde verworfen
    # Den letzten Satz hat das Modell ausgelassen – dort greift die Regel und das ist sichtbar.
    assert segments[-1]["by"] == "rules" and segments[-1]["field"] == "tf6"
    assert "ausgelassen" in result["hint"]
    # Die Texte stammen unverändert aus dem Diktat, nicht vom Modell.
    assert [s["text"] for s in segments] == split_sentences(DEMO_NOTE)
    request = fake_ollama.seen[0]
    assert request["options"]["temperature"] == 0 and request["format"]["required"] == ["zuordnung"]
    assert request["stream"] is False and request["model"] == "qwen2.5:7b"


def test_wording_help_marks_unsupported_words(world, fake_ollama):
    pfk, rid = world.pfk, _erika(world)
    draft = pfk.ok(pfk.post(f"/residents/{rid}/sis/draft"))
    assert pfk.post(f"/sis/{draft['id']}/suggest", {"field": "tf2"}).status_code == 409  # Feld ist leer
    pfk.ok(pfk.patch(f"/sis/{draft['id']}", {"fields": {"tf2": "Im Zimmer geht sie mit dem Rollator."}}))
    fake_ollama.reply = "Sie geht im Zimmer sicher mit dem Rollator und stürzt nie."
    out = pfk.ok(pfk.post(f"/sis/{draft['id']}/suggest", {"field": "tf2"}))
    assert out["suggestion"] == fake_ollama.reply
    assert out["flagged"] == ["sicher", "stürzt", "nie"]
    assert "Mobilität und Beweglichkeit" in fake_ollama.seen[-1]["messages"][1]["content"]
    # Die Hilfe speichert nichts.
    assert pfk.ok(pfk.get(f"/sis/{draft['id']}"))["fields"]["tf2"] == "Im Zimmer geht sie mit dem Rollator."


def test_wording_help_without_model_explains_itself(world):
    pfk, rid = world.pfk, _erika(world)
    draft = pfk.ok(pfk.post(f"/residents/{rid}/sis/draft"))
    pfk.ok(pfk.patch(f"/sis/{draft['id']}", {"fields": {"tf2": "Geht mit Rollator."}}))
    r = pfk.post(f"/sis/{draft['id']}/suggest", {"field": "tf2"})
    assert r.status_code == 503 and "optional" in r.json()["detail"]


def test_speech_to_text_endpoint(world, monkeypatch):
    seen = {}

    def fake(path: str):
        seen["path"] = path
        with open(path, "rb") as handle:
            seen["bytes"] = handle.read()
        return "Sie geht mit dem Rollator.", 3.2

    monkeypatch.setattr(stt, "transcribe", fake)
    out = world.azubi.ok(world.azubi.c.post("/api/stt", files={"file": ("notiz.webm", io.BytesIO(b"audio-bytes"), "audio/webm")}))
    assert out["text"] == "Sie geht mit dem Rollator." and out["duration_s"] == 3.2
    assert seen["bytes"] == b"audio-bytes" and seen["path"].endswith(".webm")
    import os
    assert not os.path.exists(seen["path"])  # Aufnahme ist gelöscht
    assert world.azubi.c.post("/api/stt", files={"file": ("leer.webm", io.BytesIO(b""), "audio/webm")}).status_code == 422
    assert world.arzt.c.post("/api/stt", files={"file": ("x.webm", io.BytesIO(b"a"), "audio/webm")}).status_code == 403


def test_speech_to_text_reports_missing_engine(world, monkeypatch):
    monkeypatch.setattr(stt, "installed", lambda: False)
    r = world.pfk.c.post("/api/stt", files={"file": ("notiz.webm", io.BytesIO(b"audio"), "audio/webm")})
    assert r.status_code == 503 and "nicht installiert" in r.json()["detail"]


def test_sis_stays_inside_the_facility(world):
    rid = world.res["Probe"]["id"]
    approved = world.pfk.ok(world.pfk.get(f"/residents/{rid}/sis"))["approved"]
    assert approved["status"] == "approved"
    for outsider in (world.arzt, world.apo):
        assert outsider.get(f"/residents/{rid}/sis").status_code == 403
        assert outsider.get(f"/sis/{approved['id']}").status_code == 403
        assert outsider.get(f"/residents/{rid}/notes").status_code == 403
        assert outsider.get("/sis/meta").status_code == 403
        assert outsider.get(f"/residents/{rid}/medications").status_code == 403
    meta = world.pfk.ok(world.pfk.get("/sis/meta"))
    assert [f["id"] for f in meta["fields"]] == list(sis_logic.FIELDS)
    assert meta["fields"][6]["title"] == "Wohnen/Häuslichkeit"
