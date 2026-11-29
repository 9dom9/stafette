"""Demo-Daten. Alles frei erfunden – keine echten Personen, Praxen oder Apotheken."""
from __future__ import annotations

import datetime as dt

from . import audit
from .config import settings
from .db import dumps, iso, new_id, next_number, now, ro, today, tx, utcnow
from .security import Ctx, hash_password
from .services import meds, sis_logic

DEMO_NOTE = (
    "Gespräch mit Frau Mustermann am Vormittag in ihrem Zimmer. "
    "Sie sagt: Ich möchte so lange wie möglich selbst zurechtkommen und nicht dauernd klingeln müssen. "
    "Zeitlich ist sie nicht immer sicher orientiert, den Wochentag verwechselt sie gelegentlich. "
    "Sie trägt rechts ein Hörgerät und braucht Hilfe beim Einsetzen. "
    "Im Zimmer geht sie mit dem Rollator, auf dem Flur braucht sie Begleitung. "
    "Vor zwei Wochen ist sie nachts auf dem Weg zur Toilette gestürzt. "
    "Den Blutzucker misst sie nicht mehr selbst, die Tabletten werden gerichtet. "
    "Über Schmerzen im rechten Knie klagt sie vor allem morgens. "
    "Beim Waschen am Waschbecken braucht sie Unterstützung für Rücken und Beine. "
    "Sie isst selbstständig, trinkt aber wenig, wenn man sie nicht erinnert. "
    "Die Tochter kommt jeden Sonntag zu Besuch. Am Singkreis nimmt sie gern teil. "
    "Ihr eigener Sessel und die Fotos der Enkel sind ihr im Zimmer wichtig."
)


def _ago(days: float = 0, hours: float = 0) -> str:
    return iso(utcnow() - dt.timedelta(days=days, hours=hours))


def _day(offset: int) -> str:
    return (today() + dt.timedelta(days=offset)).isoformat()


def _next_weekday(weekday: int, hour: int, minute: int = 0, min_days: int = 1) -> str:
    day = today() + dt.timedelta(days=min_days)
    while day.weekday() != weekday:
        day += dt.timedelta(days=1)
    return f"{day.isoformat()}T{hour:02d}:{minute:02d}"


def seed_if_empty() -> bool:
    with ro() as c:
        if c.execute("SELECT 1 FROM orgs LIMIT 1").fetchone():
            return False
    with tx() as c:
        _seed(c)
    return True


def _seed(c) -> None:
    ts = now()
    salt, digest = hash_password(settings.demo_password)

    def org(type_: str, name: str, **extra: str) -> dict:
        oid = new_id()
        row = {"id": oid, "type": type_, "name": name, "specialty": "", "street": "", "zip": "00000",
               "city": "Musterstadt", "phone": "", "fax": "", "kim": "", **extra}
        c.execute(
            "INSERT INTO orgs(id, type, name, specialty, street, zip, city, phone, fax, kim, demo, created_at) "
            "VALUES (:id,:type,:name,:specialty,:street,:zip,:city,:phone,:fax,:kim,1,:ts)", {**row, "ts": ts})
        return row

    def user(o: dict, username: str, name: str, role: str, admin: bool = False) -> Ctx:
        uid = new_id()
        c.execute(
            "INSERT INTO users(id, org_id, username, display_name, role, is_admin, pw_salt, pw_hash, demo, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,1,?)", (uid, o["id"], username, name, role, int(admin), salt, digest, ts))
        return Ctx({"id": uid, "org_id": o["id"], "username": username, "display_name": name, "role": role,
                    "is_admin": int(admin), "active": 1}, o)

    # ------------------------------------------------------ Organisationen
    fac = org("facility", "Seniorenzentrum Lindenhof", street="Lindenallee 1", phone="0000 100-0",
              fax="0000 100-9", kim="pflege@lindenhof.kim.example")
    prax = org("practice", "Hausarztpraxis Dr. Brandt", specialty="Allgemeinmedizin", street="Marktplatz 4",
               phone="0000 200-0", fax="0000 200-9", kim="praxis@brandt.kim.example")
    neuro = org("practice", "Neurologie Dr. Yilmaz", specialty="Neurologie", street="Bahnhofstraße 12",
                phone="0000 300-0", kim="praxis@yilmaz.kim.example")
    apo = org("pharmacy", "Linden-Apotheke", street="Lindenallee 20", phone="0000 400-0", fax="0000 400-9",
              kim="apotheke@linden.kim.example")
    apo2 = org("pharmacy", "Markt-Apotheke", street="Marktplatz 9", phone="0000 500-0")

    leitung = user(fac, "leitung", "Sabine Wolf", "leitung", admin=True)
    pfk = user(fac, "pfk", "Anna Keller", "pfk")
    azubi = user(fac, "azubi", "Luca Ferri", "pflege")
    arzt = user(prax, "arzt", "Dr. Jonas Brandt", "arzt", admin=True)
    mfa = user(prax, "mfa", "Melanie Schubert", "mfa")
    arzt2 = user(neuro, "neuro", "Dr. Elif Yilmaz", "arzt", admin=True)
    apotheker = user(apo, "apotheke", "Katrin Maurer", "apotheker", admin=True)
    pta = user(apo, "pta", "Tobias Lang", "pta")
    user(apo2, "markt", "Peter Hahn", "apotheker", admin=True)

    for partner, contract in ((prax, 0), (neuro, 0), (apo, 1), (apo2, 0)):
        c.execute("INSERT INTO partnerships(id, facility_id, partner_id, supply_contract, created_at) VALUES (?,?,?,?,?)",
                  (new_id(), fac["id"], partner["id"], contract, ts))
    # Absprache zur Direktübermittlung: nur Hausarztpraxis <-> Linden-Apotheke.
    c.execute("INSERT INTO direct_routes(practice_id, pharmacy_id, created_by, created_at) VALUES (?,?,?,?)",
              (prax["id"], apo["id"], arzt.user_id, ts))
    audit.log(c, None, "demo.seed", "system", "", "Demo-Daten angelegt")

    # ------------------------------------------------------ Bewohner*innen
    def resident(first: str, last: str, born: str, room: str, level: int, practice: dict, pharmacy: dict | None,
                 legal: str = "", insured: bool = True) -> str:
        rid = new_id()
        n = c.execute("SELECT COUNT(*) AS n FROM residents").fetchone()["n"] + 1
        c.execute(
            "INSERT INTO residents(id, facility_id, first_name, last_name, birth_date, ward, room, care_level, "
            "insurance_name, insurance_no, legal_rep, practice_id, pharmacy_id, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (rid, fac["id"], first, last, born, "Wohnbereich 1", room, level,
             "Muster-Krankenkasse" if insured else "", f"X00000000{n}" if insured else "", legal,
             practice["id"], pharmacy["id"] if pharmacy else None, ts, ts))
        return rid

    def consent(rid: str, o: dict, by: str = "Bewohner*in selbst", days: int = 40) -> None:
        c.execute(
            "INSERT INTO consents(id, resident_id, org_id, granted_on, granted_by, recorded_by, recorded_at) "
            "VALUES (?,?,?,?,?,?,?)", (new_id(), rid, o["id"], _day(-days), by, pfk.user_id, _ago(days)))

    erika = resident("Erika", "Mustermann", "1938-04-12", "12", 3, prax, apo)
    heinz = resident("Heinz", "Beispiel", "1941-09-03", "7", 2, prax, apo)
    gerda = resident("Gerda", "Probe", "1935-01-25", "15", 4, prax, apo,
                     legal="Tochter Petra Probe (Vorsorgevollmacht), Tel. 0000 600-1")
    walter = resident("Walter", "Testmann", "1944-06-18", "3", 2, prax, apo2)
    for rid in (erika, heinz):
        consent(rid, prax)
        consent(rid, apo)
    for o in (prax, neuro, apo):
        consent(gerda, o, by="Tochter Petra Probe (Vorsorgevollmacht)")

    # ----------------------------------------------------- Medikationsplan
    def med(rid: str, name: str, strength: str, form: str, dose: tuple[float, float, float, float], pack: float,
            norm: str, stock: float, counted_days_ago: int, prescriber: dict, substance: str = "", btm: bool = False,
            prn: str | None = None, unit: str = "Stück") -> str:
        mid = new_id()
        c.execute(
            "INSERT INTO medications(id, resident_id, name, substance, strength, form, dose_morning, dose_noon, "
            "dose_evening, dose_night, prn, prn_note, unit, pack_size, pack_norm, stock, stock_date, prescriber_id, "
            "btm, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (mid, rid, name, substance or name, strength, form, *dose, 1 if prn is not None else 0, prn or "", unit,
             pack, norm, stock, _day(-counted_days_ago), prescriber["id"], int(btm), ts, ts))
        return mid

    e_met = med(erika, "Metformin", "1000 mg", "Filmtabletten", (1, 0, 1, 0), 120, "N2", 14, 3, prax)
    med(erika, "Ramipril", "5 mg", "Tabletten", (1, 0, 0, 0), 100, "N3", 62, 3, prax)
    e_pan = med(erika, "Pantoprazol", "40 mg", "magensaftresistente Tabletten", (1, 0, 0, 0), 98, "N3", 8, 3, prax)
    med(erika, "Novaminsulfon", "500 mg", "Tabletten", (0, 0, 0, 0), 50, "N2", 14, 3, prax,
        substance="Metamizol", prn="bei Schmerzen bis zu 3 × 1 Tablette täglich")
    h_oxy = med(heinz, "Oxycodon retard", "10 mg", "Retardtabletten", (1, 0, 1, 0), 50, "N2", 14, 2, prax,
                substance="Oxycodon", btm=True)
    h_tor = med(heinz, "Torasemid", "10 mg", "Tabletten", (1, 0, 0, 0), 100, "N3", 9, 4, prax)
    med(heinz, "Macrogol", "13,1 g", "Pulver im Beutel", (1, 0, 0, 0), 50, "N2", 30, 4, prax, unit="Beutel")
    g_lev = med(gerda, "Levodopa/Benserazid", "100/25 mg", "Tabletten", (1, 1, 1, 0), 100, "N3", 12, 2, neuro)
    med(gerda, "Quetiapin", "25 mg", "Filmtabletten", (0, 0, 1, 0), 100, "N3", 40, 2, neuro)
    med(gerda, "L-Thyroxin", "75 µg", "Tabletten", (1, 0, 0, 0), 100, "N3", 70, 2, prax, substance="Levothyroxin")
    med(walter, "Bisoprolol", "2,5 mg", "Tabletten", (1, 0, 0, 0), 100, "N3", 5, 1, prax)

    # ------------------------------------------------- Rezeptanforderungen
    def rx(rid: str, practice: dict, pharmacy: dict | None, med_ids: list[str], created_by: Ctx, note: str = "") -> tuple[str, str]:
        rx_id, number = new_id(), next_number(c, "RA")
        c.execute(
            "INSERT INTO rx_requests(id, number, resident_id, facility_id, practice_id, pharmacy_id, status, note, "
            "created_by, created_at, updated_at) VALUES (?,?,?,?,?,?,'draft',?,?,?,?)",
            (rx_id, number, rid, fac["id"], practice["id"], pharmacy["id"] if pharmacy else None, note,
             created_by.user_id, ts, ts))
        for mid in med_ids:
            m = dict(c.execute("SELECT * FROM medications WHERE id = ?", (mid,)).fetchone())
            c.execute(
                "INSERT INTO rx_items(id, request_id, medication_id, name, substance, strength, form, pzn, pack_size, "
                "pack_norm, unit, dosage, btm, packs) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,1)",
                (new_id(), rx_id, mid, m["name"], m["substance"], m["strength"], m["form"], m["pzn"], m["pack_size"],
                 m["pack_norm"], m["unit"], meds.dose_text(m), m["btm"]))
        audit.log(c, created_by, "rx.create", "rx", rx_id, number)
        return rx_id, number

    def release(rx_id: str, number: str, practice: dict) -> None:
        c.execute("UPDATE rx_requests SET status = 'requested', released_by = ?, released_at = ?, updated_at = ? WHERE id = ?",
                  (pfk.user_id, now(), now(), rx_id))
        audit.log(c, pfk, "rx.release", "rx", rx_id, number, orgs=[practice["id"]])

    def issue(rx_id: str, number: str, doctor: Ctx) -> None:
        c.execute("UPDATE rx_items SET practice_status = 'issued' WHERE request_id = ?", (rx_id,))
        c.execute("UPDATE rx_requests SET status = 'issued', decided_by = ?, decided_at = ?, updated_at = ? WHERE id = ?",
                  (doctor.user_id, now(), now(), rx_id))
        audit.log(c, doctor, "rx.issue", "rx", rx_id, f"{number}, 1 von 1 verordnet", orgs=[fac["id"]])

    # A: wartet auf die Praxis – mit offener Rückfrage an die Einrichtung
    a_id, a_no = rx(erika, prax, apo, [e_met, e_pan], pfk, "Vorrat reicht nur noch wenige Tage.")
    release(a_id, a_no, prax)
    c.execute(
        "INSERT INTO messages(id, entity, entity_id, from_org, from_user, to_org, text, needs_reply, created_at) "
        "VALUES (?,?,?,?,?,?,?,1,?)",
        (new_id(), "rx", a_id, prax["id"], mfa.user_id, fac["id"],
         "Die Gesundheitskarte von Frau Mustermann wurde in diesem Quartal noch nicht eingelesen. "
         "Können Sie die Karte zur Visite am Dienstag bereitlegen?", now()))
    audit.log(c, mfa, "rx.message", "rx", a_id, a_no, orgs=[fac["id"]])

    # B: verordnet, auf dem Direktweg bei der Apotheke
    b_id, b_no = rx(heinz, prax, apo, [h_tor], pfk)
    release(b_id, b_no, prax)
    issue(b_id, b_no, arzt)
    c.execute("UPDATE rx_requests SET status = 'at_pharmacy', route = 'direct', forwarded_at = ? WHERE id = ?", (now(), b_id))
    audit.log(c, None, "rx.route_direct", "rx", b_id, b_no, orgs=[fac["id"], prax["id"], apo["id"]])

    # C: Facharzt ohne Direktabsprache – über die Einrichtung weitergegeben, geliefert, Wareneingang offen
    c_id, c_no = rx(gerda, neuro, apo, [g_lev], pfk)
    release(c_id, c_no, neuro)
    issue(c_id, c_no, arzt2)
    c.execute("UPDATE rx_requests SET status = 'at_pharmacy', route = 'via_facility', forwarded_at = ? WHERE id = ?", (now(), c_id))
    audit.log(c, pfk, "rx.forward", "rx", c_id, c_no, orgs=[neuro["id"], apo["id"]])
    c.execute("UPDATE rx_items SET pharmacy_status = 'available' WHERE request_id = ?", (c_id,))
    audit.log(c, pta, "rx.pharmacy_accept", "rx", c_id, c_no, orgs=[fac["id"], neuro["id"]])
    audit.log(c, pta, "rx.pharmacy_ready", "rx", c_id, c_no, orgs=[fac["id"], neuro["id"]])
    c.execute("UPDATE rx_requests SET status = 'delivered', planned_delivery = ?, delivered_at = ?, updated_at = ? WHERE id = ?",
              (today().isoformat(), now(), now(), c_id))
    audit.log(c, apotheker, "rx.pharmacy_deliver", "rx", c_id, c_no, orgs=[fac["id"], neuro["id"]])

    # D: Entwurf des Auszubildenden – Betäubungsmittel, wartet auf die Pflegefachkraft
    rx(heinz, prax, apo, [h_oxy], azubi, "Bestand am Wochenende gezählt.")

    # ---------------------------------------------------------------- Termine
    def appt(rid: str | None, partner: dict, kind: str, reason: str, status: str, by: Ctx, start: str | None = None,
             awaiting: dict | None = None, **extra) -> str:
        aid, number = new_id(), next_number(c, "T")
        row = {"urgency": "routine", "preferred": "", "duration_min": 15, "location": "", "transport": "none",
               "escort": 0, "transport_note": "", "feedback": "", **extra}
        c.execute(
            "INSERT INTO appointments(id, number, facility_id, partner_id, resident_id, kind, reason, urgency, preferred, "
            "status, start_at, duration_min, location, transport, escort, transport_note, proposed_by_org, awaiting_org, "
            "feedback, created_by, created_by_org, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (aid, number, fac["id"], partner["id"], rid, kind, reason, row["urgency"], row["preferred"], status, start,
             row["duration_min"], row["location"], row["transport"], row["escort"], row["transport_note"],
             by.org_id if start else None, awaiting["id"] if awaiting else None, row["feedback"], by.user_id,
             by.org_id, ts, ts))
        audit.log(c, by, "appt.create", "appt", aid, number, orgs=[fac["id"], partner["id"]])
        return aid

    appt(erika, prax, "home_visit", "Kontrolle Blutzucker, Füße ansehen.", "confirmed", pfk,
         start=_next_weekday(1, 10, 30), location="Zimmer 12", duration_min=20)
    appt(gerda, neuro, "practice_visit", "Verlaufskontrolle der Parkinson-Medikation, morgens zunehmend steif.",
         "requested", pfk, awaiting=neuro, preferred="vormittags, nicht mittwochs", transport="wheelchair",
         escort=1, transport_note="Rollstuhltransport, Tochter begleitet.")
    appt(heinz, prax, "home_visit", "Schmerztherapie besprechen.", "proposed", mfa,
         start=_next_weekday(3, 14, 0), awaiting=fac, location="Zimmer 7")
    appt(None, apo, "inspection", "Halbjährliche Überprüfung der Arzneimittelvorräte im Wohnbereich 1.", "proposed",
         apotheker, start=f"{_day(10)}T09:00", awaiting=fac, duration_min=60, location="Dienstzimmer Wohnbereich 1")
    done = appt(erika, prax, "phone", "Rückruf wegen schwankender Blutzuckerwerte.", "done", pfk,
                start=f"{_day(-1)}T11:15", awaiting=fac,
                feedback="Metformin unverändert weiter. Bitte Blutzucker-Tagesprofil am Montag und Donnerstag, "
                         "Werte zur Visite bereitlegen.")
    c.execute("UPDATE appointments SET feedback_by = ?, feedback_at = ? WHERE id = ?", (arzt.user_id, _ago(hours=20), done))

    # ------------------------------------------------------ Sprachnotiz & SIS
    segments = [{"i": i, "text": s, "field": None, "by": None} for i, s in enumerate(sis_logic.split_sentences(DEMO_NOTE))]
    c.execute(
        "INSERT INTO voice_notes(id, resident_id, facility_id, author_id, source, duration_s, stt_engine, transcript, "
        "segments, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (new_id(), erika, fac["id"], azubi.user_id, "text", None, "", DEMO_NOTE, dumps(segments), ts, ts))

    fields = {
        "b": "„Ich will niemandem zur Last fallen.“ Die Tochter ergänzt, ihre Mutter wünsche sich, morgens Zeit zu haben und nicht gedrängt zu werden.",
        "tf1": "Zur Person orientiert, zeitlich und örtlich wechselnd. Versteht kurze Sätze gut, braucht Zeit zum Antworten. Brille für die Nähe.",
        "tf2": "Geht mit Rollator kurze Strecken im Wohnbereich in Begleitung. Morgens ausgeprägte Steifigkeit, Transfer aus dem Bett mit einer Person. Laut Tochter zwei Stürze im letzten halben Jahr.",
        "tf3": "Parkinson-Medikation zu festen Zeiten, die Einnahme wird begleitet. Neurologische Kontrolle vierteljährlich. Klagt nicht über Schmerzen.",
        "tf4": "Körperpflege am Waschbecken mit Teilübernahme. Isst selbstständig mit angepasstem Besteck, Getränke werden angereicht. Nutzt tagsüber Vorlagen, nachts den Toilettenstuhl.",
        "tf5": "Die Tochter kommt zweimal pro Woche. Hört gern Volksmusik und nimmt an der Sitzgymnastik teil, wenn sie eingeladen wird.",
        "tf6": "Eigener Sessel am Fenster, Familienfotos auf der Kommode. Möchte die Zimmertür nachts einen Spalt offen haben.",
    }
    matrix = sis_logic.empty_matrix()
    for row in sis_logic.MATRIX_ROWS:
        for risk in sis_logic.RISKS:
            matrix[row][risk] = {"v": "nein", "w": None}
    matrix["tf2"]["sturz"] = {"v": "ja", "w": True}
    matrix["tf4"]["inkontinenz"] = {"v": "ja", "w": False}
    sis_id = new_id()
    c.execute(
        "INSERT INTO sis(id, resident_id, facility_id, version, status, talk_date, talk_with, fields, reviewed, sources, "
        "matrix, created_by, created_at, updated_by, updated_at, approved_by, approved_at) "
        "VALUES (?,?,?,1,'approved',?,?,?,?,?,?,?,?,?,?,?,?)",
        (sis_id, gerda, fac["id"], _day(-30), "Frau Probe und Tochter Petra Probe", dumps(fields),
         dumps({f: True for f in sis_logic.FIELDS}), dumps({}), dumps(matrix), pfk.user_id, _ago(30), pfk.user_id,
         _ago(30), pfk.user_id, _ago(30)))
    audit.log(c, pfk, "sis.approve", "sis", sis_id, "Fassung 1")
    _ = (leitung, walter)
