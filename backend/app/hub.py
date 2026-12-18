"""Live alerts over WebSockets.

Alerts are created in request threads and in the APScheduler thread, but sockets live on
the server's event loop, so `notify` hands each send to that loop thread-safely.
The browser keeps its 20-second poll as a fallback if the socket can't connect."""
from __future__ import annotations

import asyncio
import threading

_loop: asyncio.AbstractEventLoop | None = None
_conns: dict[int, set] = {}
_lock = threading.Lock()


def bind_loop(loop: asyncio.AbstractEventLoop) -> None:
    global _loop
    _loop = loop


def register(identity_id: int, ws) -> None:
    with _lock:
        _conns.setdefault(identity_id, set()).add(ws)


def unregister(identity_id: int, ws) -> None:
    with _lock:
        s = _conns.get(identity_id)
        if s:
            s.discard(ws)
            if not s:
                _conns.pop(identity_id, None)


def connected(identity_id: int) -> int:
    with _lock:
        return len(_conns.get(identity_id, ()))


async def _send(identity_id: int, ws, payload: dict) -> None:
    try:
        await ws.send_json(payload)
    except Exception:          # closed socket: forget it
        unregister(identity_id, ws)


def notify(identity_id: int, payload: dict) -> None:
    if _loop is None or _loop.is_closed():
        return
    with _lock:
        targets = list(_conns.get(identity_id, ()))
    for ws in targets:
        asyncio.run_coroutine_threadsafe(_send(identity_id, ws, payload), _loop)
