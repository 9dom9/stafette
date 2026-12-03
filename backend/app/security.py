"""Anmeldung, Sitzungen, Rollenprüfung.

- Kennwörter: scrypt mit Salt (Standardbibliothek, keine nativen Zusatzpakete).
- Sitzung: zufälliges Token im HttpOnly-Cookie (SameSite=Strict); in der
  Datenbank liegt nur der SHA-256-Hash des Tokens.
- Schreibende Anfragen brauchen zusätzlich den Header ``X-Stafette-Request: 1``.
  Fremde Webseiten können ihn nicht setzen – das ist der CSRF-Schutz.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import os
import secrets
import time
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException, Request

from .config import settings
from .db import iso, now, ro, tx, utcnow

COOKIE = "stafette_session"
SAFE_METHODS = ("GET", "HEAD", "OPTIONS")

ROLES: dict[str, tuple[str, ...]] = {
    "facility": ("leitung", "pfk", "pflege"),
    "practice": ("arzt", "mfa"),
    "pharmacy": ("apotheker", "pta"),
}
# Vorbehaltsaufgaben nach § 4 PflBG: nur diese Rollen geben frei.
PFK_ROLES = ("pfk", "leitung")

MIN_PASSWORD = 10


@dataclass
class Ctx:
    """Wer fragt gerade an?"""

    user: dict[str, Any]
    org: dict[str, Any]

    @property
    def user_id(self) -> str:
        return self.user["id"]

    @property
    def org_id(self) -> str:
        return self.org["id"]

    @property
    def org_type(self) -> str:
        return self.org["type"]

    @property
    def role(self) -> str:
        return self.user["role"]

    @property
    def is_admin(self) -> bool:
        return bool(self.user["is_admin"])


# ------------------------------------------------------------ Kennwörter

# scrypt mit N = 2^14, r = 8, p = 5 – eine der von OWASP genannten Einstellungen (16 MiB je Prüfung).
# Der Wert von p steht im gespeicherten Hash („s1$5$…“). So lassen sich die Kosten später
# erhöhen: Ältere Hashes werden weiter erkannt und bei der nächsten Anmeldung erneuert.
SCRYPT_P = max(1, int(os.getenv("STAFETTE_SCRYPT_P", "5")))
_LEGACY_P = 1  # erste Version: ohne Präfix, p = 1


def _scrypt(password: str, salt: bytes, p: int) -> str:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=p, dklen=32).hex()


def hash_password(password: str, salt_hex: str | None = None) -> tuple[str, str]:
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    return salt.hex(), f"s1${SCRYPT_P}${_scrypt(password, salt, SCRYPT_P)}"


def verify_password(password: str, salt_hex: str, stored: str) -> bool:
    p, digest = _LEGACY_P, stored
    if stored.startswith("s1$"):
        try:
            _, cost, digest = stored.split("$", 2)
            p = int(cost)
        except ValueError:
            return False
    if not 1 <= p <= 16:
        return False
    try:
        salt = bytes.fromhex(salt_hex)
    except ValueError:
        return False
    return hmac.compare_digest(_scrypt(password, salt, p), digest)


def needs_rehash(stored: str) -> bool:
    return not stored.startswith(f"s1${SCRYPT_P}$")


def check_password_rules(password: str) -> None:
    if len(password) < MIN_PASSWORD:
        raise HTTPException(422, f"Das Kennwort braucht mindestens {MIN_PASSWORD} Zeichen.")


# -------------------------------------------------------------- Sitzungen

def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_session(conn, user_id: str) -> str:
    token = secrets.token_urlsafe(32)
    ts = now()
    expires = iso(utcnow() + dt.timedelta(hours=settings.session_hours))
    conn.execute(
        "INSERT INTO sessions(token_hash, user_id, created_at, last_seen, expires_at) VALUES (?,?,?,?,?)",
        (token_hash(token), user_id, ts, ts, expires),
    )
    return token


def csrf_check(request: Request) -> None:
    if request.method not in SAFE_METHODS and request.headers.get("x-stafette-request") != "1":
        raise HTTPException(403, "Anfrage abgelehnt (Schutz-Header fehlt).")


def auth(request: Request) -> Ctx:
    """FastAPI-Abhängigkeit: liefert Benutzer*in und Organisation oder 401."""
    csrf_check(request)
    token = request.cookies.get(COOKIE)
    if not token:
        raise HTTPException(401, "Nicht angemeldet.")
    th = token_hash(token)
    ts = now()
    with ro() as c:
        session = c.execute("SELECT * FROM sessions WHERE token_hash = ?", (th,)).fetchone()
        if session is None or session["expires_at"] < ts:
            raise HTTPException(401, "Sitzung abgelaufen. Bitte erneut anmelden.")
        user = c.execute(
            "SELECT id, org_id, username, display_name, role, is_admin, active FROM users WHERE id = ?",
            (session["user_id"],),
        ).fetchone()
        if user is None or not user["active"]:
            raise HTTPException(401, "Konto ist nicht aktiv.")
        org = c.execute("SELECT * FROM orgs WHERE id = ?", (user["org_id"],)).fetchone()
    # Gleitender Ablauf: höchstens alle fünf Minuten verlängern.
    if session["last_seen"] < iso(utcnow() - dt.timedelta(minutes=5)):
        with tx() as c:
            c.execute(
                "UPDATE sessions SET last_seen = ?, expires_at = ? WHERE token_hash = ?",
                (ts, iso(utcnow() + dt.timedelta(hours=settings.session_hours)), th),
            )
    return Ctx(dict(user), dict(org))


def session_alive(th: str, user_id: str) -> bool:
    """Für offene Live-Ströme: Gibt es die Sitzung noch? Verlängert sie nicht."""
    with ro() as c:
        row = c.execute(
            "SELECT 1 FROM sessions s JOIN users u ON u.id = s.user_id "
            "WHERE s.token_hash = ? AND s.user_id = ? AND s.expires_at >= ? AND u.active = 1",
            (th, user_id, now()),
        ).fetchone()
    return row is not None


# ------------------------------------------------------- Rollenprüfungen

def need_type(ctx: Ctx, *types: str) -> None:
    if ctx.org_type not in types:
        raise HTTPException(403, "Diese Funktion steht Ihrer Organisation nicht zur Verfügung.")


def need_role(ctx: Ctx, *roles: str) -> None:
    if ctx.role not in roles:
        raise HTTPException(403, "Für diese Aktion fehlt Ihrer Rolle die Berechtigung.")


def need_pfk(ctx: Ctx) -> None:
    need_type(ctx, "facility")
    if ctx.role not in PFK_ROLES:
        raise HTTPException(
            403, "Diese Aktion ist Pflegefachkräften vorbehalten (Vorbehaltsaufgabe nach § 4 PflBG)."
        )


def need_admin(ctx: Ctx) -> None:
    if not ctx.is_admin:
        raise HTTPException(403, "Nur für Administrator*innen der Organisation.")


# ------------------------------------------------- Schutz vor Durchprobieren

_FAILS: dict[str, list[float]] = {}
_WINDOW = 600.0
_LIMIT = 5            # Fehlversuche je Gerät (IP-Adresse) und Konto
_ACCOUNT_LIMIT = 30   # Fehlversuche je Konto von allen Geräten zusammen
_IP_LIMIT = 30        # Fehlversuche je Gerät über alle Konten (verhindert auch das Fluten der Liste)
_MAX_KEYS = 5000
# Läuft Stafette hinter einem Reverse Proxy (z. B. Caddy für HTTPS), sieht der Server nur dessen Adresse.
# Dann STAFETTE_TRUST_PROXY=1 setzen: Es zählt die erste Adresse aus X-Forwarded-For.
TRUST_PROXY = os.getenv("STAFETTE_TRUST_PROXY", "0").strip().lower() in ("1", "true", "yes", "ja")
# Nur Anfragen, die wirklich vom Proxy kommen, dürfen eine andere Adresse mitbringen.
PROXY_HOSTS = {h.strip() for h in os.getenv("STAFETTE_PROXY_HOSTS", "127.0.0.1,::1").split(",") if h.strip()}
_HARD_MAX = 20000  # absolute Obergrenze, auch wenn alle Einträge gesperrt sind


def _recent(key: str) -> list[float]:
    cutoff = time.time() - _WINDOW
    recent = [t for t in _FAILS.get(key, []) if t > cutoff]
    if recent:
        _FAILS[key] = recent
    else:
        _FAILS.pop(key, None)
    return recent


def _keys(account: str, client: str) -> tuple[str, str, str]:
    account = account.strip().lower()
    return f"{client}|{account}", f"*|{account}", f"ip|{client}"


def _limit_of(key: str) -> int:
    return _ACCOUNT_LIMIT if key.startswith("*|") else _IP_LIMIT if key.startswith("ip|") else _LIMIT


def login_blocked(account: str, client: str = "") -> bool:
    """Gesperrt bei 5 Fehlversuchen dieses Geräts für dieses Konto, 30 für das Konto insgesamt
    oder 30 dieses Geräts über alle Konten.

    Wer von außen ein Kennwort errät, sperrt damit nicht sofort alle Kolleg*innen aus;
    ein verteilter Angriff auf ein Konto bleibt trotzdem begrenzt.
    """
    return any(len(_recent(key)) >= _limit_of(key) for key in _keys(account, client))


def _make_room() -> None:
    """Liste begrenzen, ohne dabei jemals eine bestehende Sperre aufzuheben."""
    for key in list(_FAILS):
        _recent(key)
    if len(_FAILS) < _MAX_KEYS:
        return
    unblocked = [k for k, v in _FAILS.items() if len(v) < _limit_of(k)]
    for key in sorted(unblocked, key=lambda k: _FAILS[k][-1])[: len(_FAILS) - _MAX_KEYS + 1]:
        _FAILS.pop(key, None)
    if len(_FAILS) >= _HARD_MAX:
        # Notfall: Speicher schützen. Kontosperren („*|“) bleiben immer, Gerätesperren fallen zuerst.
        devices = [k for k in _FAILS if not k.startswith("*|")]
        for key in sorted(devices, key=lambda k: _FAILS[k][-1])[: len(_FAILS) - _HARD_MAX + 1]:
            _FAILS.pop(key, None)


def login_failed(account: str, client: str = "") -> None:
    if len(_FAILS) >= _MAX_KEYS:
        _make_room()
    now_ts = time.time()
    for key in _keys(account, client):
        _FAILS.setdefault(key, []).append(now_ts)


def login_ok(account: str, client: str = "") -> None:
    _FAILS.pop(_keys(account, client)[0], None)


def client_of(request: Request) -> str:
    direct = request.client.host if request.client else ""
    if TRUST_PROXY and direct in PROXY_HOSTS:
        # Der Proxy hängt die echte Adresse hinten an. Was davor steht, kann der Browser frei erfinden.
        hops = [h.strip() for h in request.headers.get("x-forwarded-for", "").split(",") if h.strip()]
        if hops:
            return hops[-1]
    return direct


def reset_login_limits() -> None:
    _FAILS.clear()
