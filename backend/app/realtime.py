"""Live-Hinweise an geöffnete Browser (Server-Sent Events).

Grundsätze:

* Ein Hinweis sagt nur, *dass* sich ein Vorgang geändert hat: Art, ID, wer
  (Praxis, Apotheke, Einrichtung). Keine Namen, keine Texte. Was sich geändert
  hat, holt der Browser danach mit einer normalen, geprüften Anfrage.
* Hinweise bekommt genau, wer den Protokolleintrag zu dieser Änderung sehen
  darf. Die Liste kommt aus ``audit.log`` – es gibt keine zweite Regel.
* Verschickt wird erst nach dem COMMIT. Scheitert die Transaktion, geht nichts raus.
* Ein Strom gehört zu einer Sitzung. Abmelden, neues Kennwort oder ein
  deaktiviertes Konto beenden ihn sofort; abgelaufene Sitzungen spätestens
  nach ``CHECK_SECONDS``.
"""
from __future__ import annotations

import asyncio
import json
import threading
import time
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Awaitable, Callable, Iterable

KEEPALIVE_SECONDS = 20.0
CHECK_SECONDS = 30.0
MAX_PER_SESSION = 6
MAX_TOTAL = 500
QUEUE_SIZE = 100

# Diese Änderungen lösen keinen Hinweis aus: Anmeldung, Kennwort, Konten, Systemprüfung.
QUIET_ENTITIES = {"user", "system"}

_CLOSE = object()


@dataclass(eq=False)
class Subscriber:
    org_id: str
    user_id: str
    token_hash: str
    queue: asyncio.Queue = field(default_factory=lambda: asyncio.Queue(maxsize=QUEUE_SIZE))


_loop: asyncio.AbstractEventLoop | None = None
_subs: set[Subscriber] = set()
_lock = threading.Lock()
_pending: ContextVar[list[tuple[frozenset[str], dict[str, Any]]] | None] = ContextVar("stafette_live", default=None)


class TooManyStreams(Exception):
    pass


def set_loop(loop: asyncio.AbstractEventLoop | None) -> None:
    global _loop
    _loop = loop


# ------------------------------------------------------- an Transaktion binden

def begin() -> object:
    return _pending.set([])


def queue(orgs: Iterable[str], entity: str, entity_id: str, party: str, by: str) -> None:
    """Merkt einen Hinweis für das Ende der laufenden Transaktion vor."""
    pending = _pending.get()
    if pending is None or entity in QUIET_ENTITIES:
        return
    targets = frozenset(o for o in orgs if o)
    if targets:
        pending.append((targets, {"entity": entity, "id": entity_id, "party": party, "by": by}))


def end(token: object, committed: bool) -> None:
    pending = _pending.get() or []
    _pending.reset(token)
    if committed:
        for targets, payload in pending:
            publish(targets, payload)


# ------------------------------------------------------------------ Verteilen

def _frame(event: str, payload: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False, separators=(',', ':'))}\n\n"


def _put(sub: Subscriber, item: Any) -> None:
    if sub.queue.full():  # Ein hängender Browser verliert alte Hinweise, nicht den Abschluss.
        try:
            sub.queue.get_nowait()
        except asyncio.QueueEmpty:
            pass
    sub.queue.put_nowait(item)


def _call(fn: Callable[[], None]) -> None:
    loop = _loop
    if loop is None or loop.is_closed():
        return
    try:
        running = asyncio.get_running_loop()
    except RuntimeError:
        running = None
    if running is loop:
        fn()
    else:
        loop.call_soon_threadsafe(fn)


def publish(org_ids: Iterable[str], payload: dict[str, Any]) -> None:
    targets = set(org_ids)
    frame = _frame("change", payload)
    with _lock:
        subs = [s for s in _subs if s.org_id in targets]
    if subs:
        _call(lambda: [_put(s, frame) for s in subs])


def _close(match: Callable[[Subscriber], bool]) -> None:
    with _lock:
        subs = [s for s in _subs if match(s)]
    if subs:
        _call(lambda: [_put(s, _CLOSE) for s in subs])


def close_session(token_hash: str) -> None:
    _close(lambda s: s.token_hash == token_hash)


def close_user(user_id: str, keep_token_hash: str = "") -> None:
    _close(lambda s: s.user_id == user_id and s.token_hash != keep_token_hash)


# --------------------------------------------------------------------- Strom

def subscribe(org_id: str, user_id: str, token_hash: str) -> Subscriber:
    with _lock:
        if len(_subs) >= MAX_TOTAL or sum(1 for s in _subs if s.token_hash == token_hash) >= MAX_PER_SESSION:
            raise TooManyStreams()
        sub = Subscriber(org_id, user_id, token_hash)
        _subs.add(sub)
    return sub


def unsubscribe(sub: Subscriber) -> None:
    with _lock:
        _subs.discard(sub)


def count() -> int:
    with _lock:
        return len(_subs)


async def stream(sub: Subscriber, disconnected: Callable[[], Awaitable[bool]],
                 still_valid: Callable[[], Awaitable[bool]]) -> AsyncIterator[str]:
    """Liefert SSE-Blöcke, bis der Browser geht oder die Sitzung endet."""
    try:
        yield "retry: 5000\n" + _frame("ready", {})
        last_check = time.monotonic()
        while True:
            if await disconnected():
                return
            try:
                item = await asyncio.wait_for(sub.queue.get(), timeout=KEEPALIVE_SECONDS)
            except asyncio.TimeoutError:
                item = None
            if item is _CLOSE:
                yield _frame("ended", {})
                return
            if time.monotonic() - last_check >= CHECK_SECONDS:
                last_check = time.monotonic()
                if not await still_valid():
                    yield _frame("ended", {})
                    return
            yield item if item is not None else ": still\n\n"
    finally:
        unsubscribe(sub)
