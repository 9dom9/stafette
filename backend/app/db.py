"""SQLite: Schema, Verbindungen und kleine Helfer.

Bewusst ohne ORM. Jede schreibende Anfrage läuft in genau einer Transaktion
(``BEGIN IMMEDIATE``), damit Fachänderung und Protokolleintrag gemeinsam
gelingen oder gemeinsam scheitern.
"""
from __future__ import annotations

import datetime as dt
import json
import secrets
import sqlite3
from contextlib import contextmanager
from typing import Any, Iterator

from . import realtime
from .config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS orgs (
  id TEXT PRIMARY KEY,
  type TEXT NOT NULL CHECK (type IN ('facility','practice','pharmacy')),
  name TEXT NOT NULL,
  specialty TEXT NOT NULL DEFAULT '',
  street TEXT NOT NULL DEFAULT '',
  zip TEXT NOT NULL DEFAULT '',
  city TEXT NOT NULL DEFAULT '',
  phone TEXT NOT NULL DEFAULT '',
  fax TEXT NOT NULL DEFAULT '',
  kim TEXT NOT NULL DEFAULT '',
  demo INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
  id TEXT PRIMARY KEY,
  org_id TEXT NOT NULL REFERENCES orgs(id),
  username TEXT NOT NULL UNIQUE COLLATE NOCASE,
  display_name TEXT NOT NULL,
  role TEXT NOT NULL,
  is_admin INTEGER NOT NULL DEFAULT 0,
  pw_salt TEXT NOT NULL,
  pw_hash TEXT NOT NULL,
  active INTEGER NOT NULL DEFAULT 1,
  demo INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  last_login TEXT
);

CREATE TABLE IF NOT EXISTS sessions (
  token_hash TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  created_at TEXT NOT NULL,
  last_seen TEXT NOT NULL,
  expires_at TEXT NOT NULL
);

-- Einrichtung <-> Praxis oder Apotheke. supply_contract: Heimversorgungsvertrag (§ 12a ApoG).
CREATE TABLE IF NOT EXISTS partnerships (
  id TEXT PRIMARY KEY,
  facility_id TEXT NOT NULL REFERENCES orgs(id),
  partner_id TEXT NOT NULL REFERENCES orgs(id),
  supply_contract INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  UNIQUE (facility_id, partner_id)
);

-- Absprache Praxis <-> Apotheke zur Direktübermittlung von Verordnungen.
CREATE TABLE IF NOT EXISTS direct_routes (
  practice_id TEXT NOT NULL REFERENCES orgs(id),
  pharmacy_id TEXT NOT NULL REFERENCES orgs(id),
  created_by TEXT NOT NULL,
  created_at TEXT NOT NULL,
  PRIMARY KEY (practice_id, pharmacy_id)
);

CREATE TABLE IF NOT EXISTS invites (
  code TEXT PRIMARY KEY,
  org_id TEXT NOT NULL REFERENCES orgs(id),
  created_by TEXT NOT NULL,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  used_by_org TEXT,
  used_at TEXT
);

CREATE TABLE IF NOT EXISTS residents (
  id TEXT PRIMARY KEY,
  facility_id TEXT NOT NULL REFERENCES orgs(id),
  first_name TEXT NOT NULL,
  last_name TEXT NOT NULL,
  birth_date TEXT NOT NULL,
  ward TEXT NOT NULL DEFAULT '',
  room TEXT NOT NULL DEFAULT '',
  care_level INTEGER,
  insurance_name TEXT NOT NULL DEFAULT '',
  insurance_no TEXT NOT NULL DEFAULT '',
  legal_rep TEXT NOT NULL DEFAULT '',
  practice_id TEXT REFERENCES orgs(id),
  pharmacy_id TEXT REFERENCES orgs(id),
  active INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_residents_facility ON residents(facility_id);

-- Einwilligung der Bewohner*in (oder der gesetzlichen Vertretung) in den
-- Datenaustausch mit genau einer Praxis oder Apotheke.
CREATE TABLE IF NOT EXISTS consents (
  id TEXT PRIMARY KEY,
  resident_id TEXT NOT NULL REFERENCES residents(id),
  org_id TEXT NOT NULL REFERENCES orgs(id),
  granted_on TEXT NOT NULL,
  granted_by TEXT NOT NULL,
  recorded_by TEXT NOT NULL,
  recorded_at TEXT NOT NULL,
  revoked_at TEXT,
  revoked_by TEXT
);
CREATE INDEX IF NOT EXISTS idx_consents_resident ON consents(resident_id);

CREATE TABLE IF NOT EXISTS medications (
  id TEXT PRIMARY KEY,
  resident_id TEXT NOT NULL REFERENCES residents(id),
  name TEXT NOT NULL,
  substance TEXT NOT NULL DEFAULT '',
  strength TEXT NOT NULL DEFAULT '',
  form TEXT NOT NULL DEFAULT '',
  pzn TEXT NOT NULL DEFAULT '',
  dose_morning REAL NOT NULL DEFAULT 0,
  dose_noon REAL NOT NULL DEFAULT 0,
  dose_evening REAL NOT NULL DEFAULT 0,
  dose_night REAL NOT NULL DEFAULT 0,
  prn INTEGER NOT NULL DEFAULT 0,
  prn_note TEXT NOT NULL DEFAULT '',
  unit TEXT NOT NULL DEFAULT 'Stück',
  pack_size REAL,
  pack_norm TEXT NOT NULL DEFAULT '',
  stock REAL,
  stock_date TEXT,
  prescriber_id TEXT REFERENCES orgs(id),
  btm INTEGER NOT NULL DEFAULT 0,
  paper_rx INTEGER NOT NULL DEFAULT 0,
  note TEXT NOT NULL DEFAULT '',
  active INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_meds_resident ON medications(resident_id);

CREATE TABLE IF NOT EXISTS rx_requests (
  id TEXT PRIMARY KEY,
  number TEXT NOT NULL UNIQUE,
  resident_id TEXT NOT NULL REFERENCES residents(id),
  facility_id TEXT NOT NULL REFERENCES orgs(id),
  practice_id TEXT NOT NULL REFERENCES orgs(id),
  pharmacy_id TEXT REFERENCES orgs(id),
  status TEXT NOT NULL,
  note TEXT NOT NULL DEFAULT '',
  route TEXT,
  rx_reference TEXT NOT NULL DEFAULT '',
  planned_delivery TEXT,
  cancel_reason TEXT NOT NULL DEFAULT '',
  created_by TEXT NOT NULL,
  created_at TEXT NOT NULL,
  released_by TEXT,
  released_at TEXT,
  decided_by TEXT,
  decided_at TEXT,
  forwarded_at TEXT,
  delivered_at TEXT,
  received_by TEXT,
  received_at TEXT,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_rx_facility ON rx_requests(facility_id, status);
CREATE INDEX IF NOT EXISTS idx_rx_practice ON rx_requests(practice_id, status);
CREATE INDEX IF NOT EXISTS idx_rx_pharmacy ON rx_requests(pharmacy_id, status);

CREATE TABLE IF NOT EXISTS rx_items (
  id TEXT PRIMARY KEY,
  request_id TEXT NOT NULL REFERENCES rx_requests(id) ON DELETE CASCADE,
  medication_id TEXT REFERENCES medications(id),
  name TEXT NOT NULL,
  substance TEXT NOT NULL DEFAULT '',
  strength TEXT NOT NULL DEFAULT '',
  form TEXT NOT NULL DEFAULT '',
  pzn TEXT NOT NULL DEFAULT '',
  pack_size REAL,
  pack_norm TEXT NOT NULL DEFAULT '',
  unit TEXT NOT NULL DEFAULT 'Stück',
  dosage TEXT NOT NULL DEFAULT '',
  btm INTEGER NOT NULL DEFAULT 0,
  paper_rx INTEGER NOT NULL DEFAULT 0,
  packs INTEGER NOT NULL DEFAULT 1,
  practice_status TEXT NOT NULL DEFAULT 'open',
  practice_note TEXT NOT NULL DEFAULT '',
  pharmacy_status TEXT NOT NULL DEFAULT 'open',
  pharmacy_note TEXT NOT NULL DEFAULT '',
  received_packs INTEGER
);
CREATE INDEX IF NOT EXISTS idx_rx_items_request ON rx_items(request_id);

CREATE TABLE IF NOT EXISTS appointments (
  id TEXT PRIMARY KEY,
  number TEXT NOT NULL UNIQUE,
  facility_id TEXT NOT NULL REFERENCES orgs(id),
  partner_id TEXT NOT NULL REFERENCES orgs(id),
  resident_id TEXT REFERENCES residents(id),
  kind TEXT NOT NULL,
  reason TEXT NOT NULL,
  urgency TEXT NOT NULL DEFAULT 'routine',
  preferred TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL,
  start_at TEXT,
  duration_min INTEGER NOT NULL DEFAULT 15,
  location TEXT NOT NULL DEFAULT '',
  transport TEXT NOT NULL DEFAULT 'none',
  escort INTEGER NOT NULL DEFAULT 0,
  transport_note TEXT NOT NULL DEFAULT '',
  proposed_by_org TEXT,
  awaiting_org TEXT,
  feedback TEXT NOT NULL DEFAULT '',
  feedback_by TEXT,
  feedback_at TEXT,
  ack_by TEXT,
  ack_at TEXT,
  close_reason TEXT NOT NULL DEFAULT '',
  closed_by_org TEXT,
  created_by TEXT NOT NULL,
  created_by_org TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_appt_facility ON appointments(facility_id, status);
CREATE INDEX IF NOT EXISTS idx_appt_partner ON appointments(partner_id, status);

-- Rückfragen hängen immer an einem Vorgang und gehen an genau eine Organisation.
CREATE TABLE IF NOT EXISTS messages (
  id TEXT PRIMARY KEY,
  entity TEXT NOT NULL,
  entity_id TEXT NOT NULL,
  from_org TEXT NOT NULL REFERENCES orgs(id),
  from_user TEXT NOT NULL REFERENCES users(id),
  to_org TEXT NOT NULL REFERENCES orgs(id),
  text TEXT NOT NULL,
  needs_reply INTEGER NOT NULL DEFAULT 0,
  resolved_at TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_entity ON messages(entity, entity_id);

-- Anhänge an Rückfragen (PDF, PNG, JPG). Die Datei liegt unter data/anhaenge/<storage_name>.
-- Bis die Nachricht abgeschickt ist, ist message_id leer; solche Reste werden aufgeräumt.
CREATE TABLE IF NOT EXISTS attachments (
  id TEXT PRIMARY KEY,
  entity TEXT NOT NULL,
  entity_id TEXT NOT NULL,
  message_id TEXT REFERENCES messages(id),
  org_id TEXT NOT NULL REFERENCES orgs(id),
  uploaded_by TEXT NOT NULL REFERENCES users(id),
  filename TEXT NOT NULL,
  mime_type TEXT NOT NULL,
  size_bytes INTEGER NOT NULL,
  storage_name TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_attachments_message ON attachments(message_id);

CREATE TABLE IF NOT EXISTS voice_notes (
  id TEXT PRIMARY KEY,
  resident_id TEXT NOT NULL REFERENCES residents(id),
  facility_id TEXT NOT NULL REFERENCES orgs(id),
  author_id TEXT NOT NULL REFERENCES users(id),
  source TEXT NOT NULL,
  duration_s REAL,
  stt_engine TEXT NOT NULL DEFAULT '',
  transcript TEXT NOT NULL,
  segments TEXT NOT NULL DEFAULT '[]',
  classifier TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'new',
  used_in_sis TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_notes_resident ON voice_notes(resident_id);

CREATE TABLE IF NOT EXISTS sis (
  id TEXT PRIMARY KEY,
  resident_id TEXT NOT NULL REFERENCES residents(id),
  facility_id TEXT NOT NULL REFERENCES orgs(id),
  version INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'draft',
  talk_date TEXT,
  talk_with TEXT NOT NULL DEFAULT '',
  fields TEXT NOT NULL DEFAULT '{}',
  reviewed TEXT NOT NULL DEFAULT '{}',
  sources TEXT NOT NULL DEFAULT '{}',
  matrix TEXT NOT NULL DEFAULT '{}',
  created_by TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_by TEXT,
  updated_at TEXT NOT NULL,
  approved_by TEXT,
  approved_at TEXT,
  UNIQUE (resident_id, version)
);

-- Protokoll: nur anfügen, jede Zeile trägt den Hash der vorherigen.
CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT NOT NULL,
  org_id TEXT,
  user_id TEXT,
  actor TEXT NOT NULL DEFAULT '',
  action TEXT NOT NULL,
  entity TEXT NOT NULL,
  entity_id TEXT NOT NULL DEFAULT '',
  summary TEXT NOT NULL DEFAULT '',
  visible_to TEXT NOT NULL DEFAULT '',
  prev_hash TEXT NOT NULL,
  hash TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_entity ON audit(entity, entity_id);

CREATE TABLE IF NOT EXISTS counters (
  key TEXT PRIMARY KEY,
  value INTEGER NOT NULL
);
"""


def connect() -> sqlite3.Connection:
    settings.db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(settings.db_path), timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def tx() -> Iterator[sqlite3.Connection]:
    """Schreibende Transaktion. Bei jeder Ausnahme wird zurückgerollt."""
    conn = connect()
    live = realtime.begin()  # Live-Hinweise erst nach dem COMMIT verschicken
    committed = False
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.execute("COMMIT")
        committed = True
    except BaseException:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()
        realtime.end(live, committed)


@contextmanager
def ro() -> Iterator[sqlite3.Connection]:
    """Nur lesen."""
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


# Spalten, die nach der ersten Version dazugekommen sind. Bestehende Datenbanken
# werden beim Start ergänzt – niemand muss seine Daten löschen.
MIGRATIONS = (
    ("medications", "paper_rx", "INTEGER NOT NULL DEFAULT 0"),
    ("rx_items", "paper_rx", "INTEGER NOT NULL DEFAULT 0"),
)


def init_db() -> None:
    conn = connect()
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
        for table, column, ddl in MIGRATIONS:
            existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
            if column not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
    finally:
        conn.close()


# ---------------------------------------------------------------- Helfer

def new_id() -> str:
    return secrets.token_hex(6)


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def iso(value: dt.datetime) -> str:
    return value.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def now() -> str:
    return iso(utcnow())


def today() -> dt.date:
    return dt.date.today()


def local_now() -> str:
    """Ortszeit ohne Zeitzone – Termine werden so gespeichert, wie sie vereinbart wurden."""
    return dt.datetime.now().strftime("%Y-%m-%dT%H:%M")


def one(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def many(rows: Any) -> list[dict[str, Any]]:
    return [dict(r) for r in rows]


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def loads(value: str | None, default: Any) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


def next_number(conn: sqlite3.Connection, prefix: str) -> str:
    """Laufende, gut lesbare Vorgangsnummer, z. B. RA-2026-0007."""
    year = today().year
    key = f"{prefix}-{year}"
    conn.execute(
        "INSERT INTO counters(key, value) VALUES (?, 1) "
        "ON CONFLICT(key) DO UPDATE SET value = value + 1",
        (key,),
    )
    value = conn.execute("SELECT value FROM counters WHERE key = ?", (key,)).fetchone()["value"]
    return f"{key}-{value:04d}"
