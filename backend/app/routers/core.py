"""Anmeldung, Organisation, Team, Partner, System und Protokoll."""
from __future__ import annotations

import datetime as dt
import secrets
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .. import VERSION, audit, realtime
from ..access import ORG_PUBLIC
from ..config import settings
from ..db import iso, many, new_id, now, ro, tx, utcnow
from ..security import (COOKIE, ROLES, Ctx, auth, check_password_rules, create_session, csrf_check,
                        client_of, hash_password, login_blocked, login_failed, login_ok, need_admin, need_type,
                        needs_rehash, token_hash, verify_password)
from ..services import llm, stt

router = APIRouter(prefix="/api")

DEFAULT_ADMIN_ROLE = {"facility": "leitung", "practice": "arzt", "pharmacy": "apotheker"}
_DUMMY_SALT, _DUMMY_HASH = hash_password("kein-konto")
_INVITE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _me(ctx: Ctx) -> dict:
    return {
        "user": {k: ctx.user[k] for k in ("id", "username", "display_name", "role", "is_admin")},
        "org": {k: ctx.org[k] for k in ORG_PUBLIC},
        "settings": {
            "demo": settings.demo,
            "browser_stt": settings.allow_browser_stt,
            "low_stock_days": settings.low_stock_days,
        },
    }


# ------------------------------------------------------------- öffentlich

@router.get("/public")
def public_info():
    """Was die Anmeldeseite wissen muss. Demo-Zugänge nur im Demo-Modus."""
    out: dict = {"version": VERSION, "demo": settings.demo, "registration": settings.allow_registration}
    if settings.demo:
        with ro() as c:
            out["accounts"] = many(c.execute(
                "SELECT u.username, u.display_name, u.role, o.name AS org_name, o.type AS org_type "
                "FROM users u JOIN orgs o ON o.id = u.org_id WHERE u.demo = 1 AND u.active = 1 "
                "ORDER BY CASE o.type WHEN 'facility' THEN 0 WHEN 'practice' THEN 1 ELSE 2 END, o.name, u.is_admin, u.username"
            ))
        out["password"] = settings.demo_password
    return out


# -------------------------------------------------------------- Anmeldung

class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=200)


@router.post("/auth/login")
def login(body: LoginIn, request: Request, response: Response):
    csrf_check(request)
    key, client = body.username.strip().lower(), client_of(request)
    if login_blocked(key, client):
        raise HTTPException(429, "Zu viele Fehlversuche. Bitte in einigen Minuten erneut versuchen.")
    with tx() as c:
        user = c.execute("SELECT * FROM users WHERE username = ?", (body.username.strip(),)).fetchone()
        if user is None:
            verify_password(body.password, _DUMMY_SALT, _DUMMY_HASH)  # gleiche Antwortzeit
            ok = False
        else:
            ok = bool(user["active"]) and verify_password(body.password, user["pw_salt"], user["pw_hash"])
        if not ok:
            login_failed(key, client)
            raise HTTPException(401, "Benutzername oder Kennwort ist falsch.")
        login_ok(key, client)
        if needs_rehash(user["pw_hash"]):
            # Hash stammt aus einer Version mit schwächeren Einstellungen: jetzt erneuern.
            salt, digest = hash_password(body.password)
            c.execute("UPDATE users SET pw_salt = ?, pw_hash = ? WHERE id = ?", (salt, digest, user["id"]))
        org = c.execute("SELECT * FROM orgs WHERE id = ?", (user["org_id"],)).fetchone()
        ctx = Ctx(dict(user), dict(org))
        token = create_session(c, user["id"])
        c.execute("UPDATE users SET last_login = ? WHERE id = ?", (now(), user["id"]))
        c.execute("DELETE FROM sessions WHERE expires_at < ?", (now(),))
        audit.log(c, ctx, "auth.login", "user", user["id"])
    response.set_cookie(
        COOKIE, token, httponly=True, samesite="strict", path="/",
        secure=request.url.scheme == "https", max_age=int(settings.session_hours * 3600),
    )
    return _me(ctx)


@router.post("/auth/logout")
def logout(request: Request, response: Response):
    csrf_check(request)
    token = request.cookies.get(COOKIE)
    if token:
        with tx() as c:
            c.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash(token),))
        realtime.close_session(token_hash(token))
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@router.get("/auth/me")
def me(ctx: Ctx = Depends(auth)):
    return _me(ctx)


class PasswordIn(BaseModel):
    old_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=1, max_length=200)


@router.post("/auth/password")
def change_password(body: PasswordIn, request: Request, ctx: Ctx = Depends(auth)):
    check_password_rules(body.new_password)
    # Dieselbe Bremse wie bei der Anmeldung: Eine offene Sitzung darf das Kennwort nicht durchprobieren.
    key, client = f"kennwort:{ctx.user_id}", client_of(request)
    if login_blocked(key, client):
        raise HTTPException(429, "Zu viele Fehlversuche. Bitte in einigen Minuten erneut versuchen.")
    with tx() as c:
        user = c.execute("SELECT * FROM users WHERE id = ?", (ctx.user_id,)).fetchone()
        if not verify_password(body.old_password, user["pw_salt"], user["pw_hash"]):
            login_failed(key, client)
            raise HTTPException(403, "Das bisherige Kennwort stimmt nicht.")
        login_ok(key, client)
        salt, digest = hash_password(body.new_password)
        c.execute("UPDATE users SET pw_salt = ?, pw_hash = ? WHERE id = ?", (salt, digest, ctx.user_id))
        # Alle anderen Sitzungen beenden.
        current = token_hash(request.cookies.get(COOKIE, ""))
        c.execute("DELETE FROM sessions WHERE user_id = ? AND token_hash <> ?", (ctx.user_id, current))
        audit.log(c, ctx, "auth.password", "user", ctx.user_id)
    realtime.close_user(ctx.user_id, keep_token_hash=current)
    return {"ok": True}


# ---------------------------------------------------------- Registrierung

class OrgIn(BaseModel):
    type: Literal["facility", "practice", "pharmacy"]
    name: str = Field(min_length=2, max_length=120)
    specialty: str = Field("", max_length=80)
    street: str = Field("", max_length=120)
    zip: str = Field("", max_length=10)
    city: str = Field("", max_length=80)
    phone: str = Field("", max_length=40)
    fax: str = Field("", max_length=40)
    kim: str = Field("", max_length=120)


class RegisterIn(BaseModel):
    org: OrgIn
    username: str = Field(min_length=3, max_length=40, pattern=r"^[A-Za-z0-9._-]+$")
    display_name: str = Field(min_length=2, max_length=80)
    password: str = Field(min_length=1, max_length=200)
    invite_code: str = Field("", max_length=20)


def _normalize_code(code: str) -> str:
    return "".join(ch for ch in code.upper() if ch.isalnum())


def _connect_by_code(c, org_id: str, org_type: str, code: str) -> dict:
    """Verknüpft zwei Organisationen über einen Einladungscode."""
    invite = c.execute("SELECT * FROM invites WHERE code = ?", (_normalize_code(code),)).fetchone()
    if invite is None or invite["used_at"] or invite["expires_at"] < now():
        raise HTTPException(422, "Der Einladungscode ist ungültig oder abgelaufen.")
    if invite["org_id"] == org_id:
        raise HTTPException(422, "Der Code stammt von der eigenen Organisation.")
    inviter = c.execute("SELECT * FROM orgs WHERE id = ?", (invite["org_id"],)).fetchone()
    types = {org_type, inviter["type"]}
    if "facility" not in types or len(types) != 2:
        raise HTTPException(422, "Verknüpft werden immer eine Pflegeeinrichtung und eine Praxis oder Apotheke.")
    facility_id, partner_id = (org_id, inviter["id"]) if org_type == "facility" else (inviter["id"], org_id)
    c.execute(
        "INSERT OR IGNORE INTO partnerships(id, facility_id, partner_id, supply_contract, created_at) VALUES (?,?,?,0,?)",
        (new_id(), facility_id, partner_id, now()),
    )
    c.execute("UPDATE invites SET used_by_org = ?, used_at = ? WHERE code = ?", (org_id, now(), invite["code"]))
    return dict(inviter)


@router.post("/auth/register")
def register(body: RegisterIn, request: Request):
    """Neue Organisation mit erstem Administrationskonto."""
    csrf_check(request)
    if not settings.allow_registration:
        raise HTTPException(403, "Die Registrierung ist abgeschaltet.")
    check_password_rules(body.password)
    with tx() as c:
        if c.execute("SELECT 1 FROM users WHERE username = ?", (body.username,)).fetchone():
            raise HTTPException(409, "Dieser Benutzername ist bereits vergeben.")
        org_id, user_id, ts = new_id(), new_id(), now()
        o = body.org
        c.execute(
            "INSERT INTO orgs(id, type, name, specialty, street, zip, city, phone, fax, kim, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (org_id, o.type, o.name.strip(), o.specialty.strip(), o.street.strip(), o.zip.strip(),
             o.city.strip(), o.phone.strip(), o.fax.strip(), o.kim.strip(), ts),
        )
        salt, digest = hash_password(body.password)
        c.execute(
            "INSERT INTO users(id, org_id, username, display_name, role, is_admin, pw_salt, pw_hash, created_at) "
            "VALUES (?,?,?,?,?,1,?,?,?)",
            (user_id, org_id, body.username, body.display_name.strip(), DEFAULT_ADMIN_ROLE[o.type], salt, digest, ts),
        )
        org = dict(c.execute("SELECT * FROM orgs WHERE id = ?", (org_id,)).fetchone())
        user = dict(c.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone())
        ctx = Ctx(user, org)
        audit.log(c, ctx, "org.register", "org", org_id, o.name.strip())
        if body.invite_code.strip():
            inviter = _connect_by_code(c, org_id, o.type, body.invite_code)
            audit.log(c, ctx, "partner.connect", "org", inviter["id"], inviter["name"], orgs=[inviter["id"]])
    return {"ok": True}


# ------------------------------------------------------------ Organisation

class OrgPatch(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=120)
    specialty: str | None = Field(None, max_length=80)
    street: str | None = Field(None, max_length=120)
    zip: str | None = Field(None, max_length=10)
    city: str | None = Field(None, max_length=80)
    phone: str | None = Field(None, max_length=40)
    fax: str | None = Field(None, max_length=40)
    kim: str | None = Field(None, max_length=120)


@router.put("/org")
def update_org(body: OrgPatch, ctx: Ctx = Depends(auth)):
    need_admin(ctx)
    changes = {k: v.strip() for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    if changes:
        with tx() as c:
            sets = ", ".join(f"{k} = ?" for k in changes)
            c.execute(f"UPDATE orgs SET {sets} WHERE id = ?", (*changes.values(), ctx.org_id))
            audit.log(c, ctx, "org.update", "org", ctx.org_id)
    with ro() as c:
        row = c.execute("SELECT * FROM orgs WHERE id = ?", (ctx.org_id,)).fetchone()
    return {k: row[k] for k in ORG_PUBLIC}


# -------------------------------------------------------------------- Team

class UserIn(BaseModel):
    username: str = Field(min_length=3, max_length=40, pattern=r"^[A-Za-z0-9._-]+$")
    display_name: str = Field(min_length=2, max_length=80)
    role: str
    password: str = Field(min_length=1, max_length=200)
    is_admin: bool = False


class UserPatch(BaseModel):
    display_name: str | None = Field(None, min_length=2, max_length=80)
    role: str | None = None
    is_admin: bool | None = None
    active: bool | None = None
    password: str | None = Field(None, min_length=1, max_length=200)


_USER_COLS = "id, username, display_name, role, is_admin, active, created_at, last_login"


def _check_role(ctx: Ctx, role: str) -> None:
    if role not in ROLES[ctx.org_type]:
        raise HTTPException(422, "Diese Rolle gibt es für Ihre Organisation nicht.")


@router.get("/users")
def list_users(ctx: Ctx = Depends(auth)):
    need_admin(ctx)
    with ro() as c:
        return many(c.execute(
            f"SELECT {_USER_COLS} FROM users WHERE org_id = ? ORDER BY active DESC, display_name", (ctx.org_id,)
        ))


@router.post("/users")
def create_user(body: UserIn, ctx: Ctx = Depends(auth)):
    need_admin(ctx)
    _check_role(ctx, body.role)
    check_password_rules(body.password)
    with tx() as c:
        if c.execute("SELECT 1 FROM users WHERE username = ?", (body.username,)).fetchone():
            raise HTTPException(409, "Dieser Benutzername ist bereits vergeben.")
        uid = new_id()
        salt, digest = hash_password(body.password)
        c.execute(
            "INSERT INTO users(id, org_id, username, display_name, role, is_admin, pw_salt, pw_hash, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (uid, ctx.org_id, body.username, body.display_name.strip(), body.role, int(body.is_admin), salt, digest, now()),
        )
        audit.log(c, ctx, "user.create", "user", uid, f"{body.display_name.strip()} ({body.role})")
        return dict(c.execute(f"SELECT {_USER_COLS} FROM users WHERE id = ?", (uid,)).fetchone())


@router.patch("/users/{user_id}")
def update_user(user_id: str, body: UserPatch, ctx: Ctx = Depends(auth)):
    need_admin(ctx)
    data = body.model_dump(exclude_unset=True)
    with tx() as c:
        target = c.execute("SELECT * FROM users WHERE id = ? AND org_id = ?", (user_id, ctx.org_id)).fetchone()
        if target is None:
            raise HTTPException(404, "Konto nicht gefunden.")
        if data.get("role") is not None:
            _check_role(ctx, data["role"])
        loses_admin = (data.get("is_admin") is False or data.get("active") is False) and target["is_admin"]
        if loses_admin:
            others = c.execute(
                "SELECT COUNT(*) AS n FROM users WHERE org_id = ? AND is_admin = 1 AND active = 1 AND id <> ?",
                (ctx.org_id, user_id),
            ).fetchone()["n"]
            if others == 0:
                raise HTTPException(409, "Mindestens ein aktives Administrationskonto muss bleiben.")
        sets, params = [], []
        for key in ("display_name", "role"):
            if data.get(key) is not None:
                sets.append(f"{key} = ?")
                params.append(data[key].strip())
        for key in ("is_admin", "active"):
            if data.get(key) is not None:
                sets.append(f"{key} = ?")
                params.append(int(data[key]))
        if data.get("password"):
            check_password_rules(data["password"])
            salt, digest = hash_password(data["password"])
            sets += ["pw_salt = ?", "pw_hash = ?"]
            params += [salt, digest]
        if sets:
            c.execute(f"UPDATE users SET {', '.join(sets)} WHERE id = ?", (*params, user_id))
        ended = bool(data.get("password") or data.get("active") is False)
        if ended:
            c.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        audit.log(c, ctx, "user.update", "user", user_id, target["display_name"])
        out = dict(c.execute(f"SELECT {_USER_COLS} FROM users WHERE id = ?", (user_id,)).fetchone())
    if ended:
        realtime.close_user(user_id)
    return out


# ----------------------------------------------------------------- Partner

_ORG_COLS = ", ".join(f"o.{k}" for k in ORG_PUBLIC)


@router.get("/partners")
def partners(ctx: Ctx = Depends(auth)):
    with ro() as c:
        if ctx.org_type == "facility":
            rows = many(c.execute(
                f"SELECT {_ORG_COLS}, p.supply_contract, p.created_at AS linked_at FROM partnerships p "
                "JOIN orgs o ON o.id = p.partner_id WHERE p.facility_id = ? "
                "ORDER BY CASE o.type WHEN 'practice' THEN 0 ELSE 1 END, o.name",
                (ctx.org_id,),
            ))
            ids = [r["id"] for r in rows]
            direct = []
            if ids:
                marks = ",".join("?" * len(ids))
                direct = many(c.execute(
                    f"SELECT practice_id, pharmacy_id FROM direct_routes "
                    f"WHERE practice_id IN ({marks}) AND pharmacy_id IN ({marks})", (*ids, *ids),
                ))
            return {"partners": rows, "direct_routes": direct, "facilities": [], "counterparts": []}

        facilities = many(c.execute(
            f"SELECT {_ORG_COLS}, p.supply_contract, p.created_at AS linked_at FROM partnerships p "
            "JOIN orgs o ON o.id = p.facility_id WHERE p.partner_id = ? ORDER BY o.name",
            (ctx.org_id,),
        ))
        other_type = "pharmacy" if ctx.org_type == "practice" else "practice"
        counterparts = many(c.execute(
            f"SELECT DISTINCT {_ORG_COLS} FROM partnerships mine "
            "JOIN partnerships theirs ON theirs.facility_id = mine.facility_id "
            "JOIN orgs o ON o.id = theirs.partner_id WHERE mine.partner_id = ? AND o.type = ? ORDER BY o.name",
            (ctx.org_id, other_type),
        ))
        for row in counterparts:
            practice_id, pharmacy_id = (ctx.org_id, row["id"]) if ctx.org_type == "practice" else (row["id"], ctx.org_id)
            row["direct"] = c.execute(
                "SELECT 1 FROM direct_routes WHERE practice_id = ? AND pharmacy_id = ?", (practice_id, pharmacy_id)
            ).fetchone() is not None
        return {"partners": [], "direct_routes": [], "facilities": facilities, "counterparts": counterparts}


class SupplyIn(BaseModel):
    supply_contract: bool


@router.patch("/partners/{partner_id}")
def set_supply_contract(partner_id: str, body: SupplyIn, ctx: Ctx = Depends(auth)):
    """Die Einrichtung hält fest, ob mit der Apotheke ein Heimversorgungsvertrag besteht."""
    need_type(ctx, "facility")
    need_admin(ctx)
    with tx() as c:
        link = c.execute(
            "SELECT p.id, o.type, o.name FROM partnerships p JOIN orgs o ON o.id = p.partner_id "
            "WHERE p.facility_id = ? AND p.partner_id = ?", (ctx.org_id, partner_id),
        ).fetchone()
        if link is None:
            raise HTTPException(404, "Partner nicht gefunden.")
        if link["type"] != "pharmacy":
            raise HTTPException(422, "Ein Heimversorgungsvertrag besteht nur mit Apotheken.")
        c.execute("UPDATE partnerships SET supply_contract = ? WHERE id = ?", (int(body.supply_contract), link["id"]))
        audit.log(c, ctx, "partner.contract_on" if body.supply_contract else "partner.contract_off",
                  "org", partner_id, link["name"], orgs=[partner_id])
    return {"ok": True}


@router.get("/invites")
def list_invites(ctx: Ctx = Depends(auth)):
    need_admin(ctx)
    with ro() as c:
        return many(c.execute(
            "SELECT code, created_at, expires_at FROM invites WHERE org_id = ? AND used_at IS NULL AND expires_at > ? "
            "ORDER BY created_at DESC", (ctx.org_id, now()),
        ))


@router.post("/invites")
def create_invite(ctx: Ctx = Depends(auth)):
    need_admin(ctx)
    code = "".join(secrets.choice(_INVITE_ALPHABET) for _ in range(8))
    expires = iso(utcnow() + dt.timedelta(days=14))
    with tx() as c:
        c.execute("INSERT INTO invites(code, org_id, created_by, created_at, expires_at) VALUES (?,?,?,?,?)",
                  (code, ctx.org_id, ctx.user_id, now(), expires))
        audit.log(c, ctx, "invite.create", "org", ctx.org_id)
    return {"code": code, "expires_at": expires}


class ConnectIn(BaseModel):
    code: str = Field(min_length=4, max_length=20)


@router.post("/partners/connect")
def connect_partner(body: ConnectIn, ctx: Ctx = Depends(auth)):
    need_admin(ctx)
    with tx() as c:
        inviter = _connect_by_code(c, ctx.org_id, ctx.org_type, body.code)
        audit.log(c, ctx, "partner.connect", "org", inviter["id"], inviter["name"], orgs=[inviter["id"]])
    return {"ok": True, "name": inviter["name"]}


class DirectIn(BaseModel):
    org_id: str
    active: bool


@router.put("/direct-routes")
def set_direct_route(body: DirectIn, ctx: Ctx = Depends(auth)):
    """Praxis und Apotheke halten ihre Absprache zur Direktübermittlung fest."""
    need_type(ctx, "practice", "pharmacy")
    need_admin(ctx)
    practice_id, pharmacy_id = (ctx.org_id, body.org_id) if ctx.org_type == "practice" else (body.org_id, ctx.org_id)
    expected = "pharmacy" if ctx.org_type == "practice" else "practice"
    with tx() as c:
        other = c.execute("SELECT * FROM orgs WHERE id = ? AND type = ?", (body.org_id, expected)).fetchone()
        shared = c.execute(
            "SELECT 1 FROM partnerships a JOIN partnerships b ON a.facility_id = b.facility_id "
            "WHERE a.partner_id = ? AND b.partner_id = ? LIMIT 1", (practice_id, pharmacy_id),
        ).fetchone()
        if other is None or shared is None:
            raise HTTPException(422, "Es gibt keine gemeinsam versorgte Einrichtung mit dieser Organisation.")
        if body.active:
            c.execute(
                "INSERT OR IGNORE INTO direct_routes(practice_id, pharmacy_id, created_by, created_at) VALUES (?,?,?,?)",
                (practice_id, pharmacy_id, ctx.user_id, now()),
            )
        else:
            c.execute("DELETE FROM direct_routes WHERE practice_id = ? AND pharmacy_id = ?", (practice_id, pharmacy_id))
        audit.log(c, ctx, "direct.on" if body.active else "direct.off", "org", body.org_id, other["name"],
                  orgs=[body.org_id])
    return {"ok": True}


# ------------------------------------------------------- System & Protokoll

@router.get("/system")
def system_status(ctx: Ctx = Depends(auth)):
    return {
        "version": VERSION,
        "demo": settings.demo,
        "llm": llm.status(),
        "stt": stt.status(),
        "browser_stt": settings.allow_browser_stt,
        "low_stock_days": settings.low_stock_days,
    }


@router.get("/audit")
def audit_list(limit: int = 200, ctx: Ctx = Depends(auth)):
    with ro() as c:
        return audit.recent(c, ctx.org_id, max(1, min(limit, 1000)))


@router.get("/audit/verify")
def audit_verify(ctx: Ctx = Depends(auth)):
    with ro() as c:
        return audit.verify(c)
