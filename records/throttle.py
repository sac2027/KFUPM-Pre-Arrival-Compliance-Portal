"""
Fixed-window failure counters (table verify_attempts). Only FAILED sign-ins count: a successful one is cleared, so a
lab or household sharing one IP is never locked out by students who typed everything right.
Pure decision in `next_window`; storage in `peek`/`bump`/`clear`.
"""
import hashlib
import time
from dataclasses import dataclass

from .models import VerifyAttempt


@dataclass(frozen=True)
class Window:
    window_start: int
    count: int


@dataclass(frozen=True)
class Decision:
    allowed: bool
    row: Window
    retry_after: int | None = None


def next_window(row: Window | None, now: int, limit: int, window_seconds: int) -> Decision:
    if row is None or now - row.window_start >= window_seconds:
        return Decision(True, Window(now, 1))
    nxt = Window(row.window_start, row.count + 1)
    if nxt.count > limit:
        return Decision(False, nxt, row.window_start + window_seconds - now)
    return Decision(True, nxt)


def _now() -> int:
    return int(time.time())


def _read(key: str) -> Window | None:
    row = VerifyAttempt.objects.filter(key=key).values_list('window_start', 'count').first()
    return Window(*row) if row else None


def peek(key: str, limit: int, window_seconds: int, now: int | None = None) -> tuple[bool, int | None]:
    """Is this key already over its limit (without counting anything)? → (allowed, retry_after)."""
    now = _now() if now is None else now
    row = _read(key)
    if row is None or now - row.window_start >= window_seconds or row.count < limit:
        return True, None
    return False, row.window_start + window_seconds - now


def bump(key: str, limit: int, window_seconds: int, now: int | None = None) -> None:
    """Records one failure."""
    now = _now() if now is None else now
    d = next_window(_read(key), now, limit, window_seconds)
    VerifyAttempt.objects.update_or_create(key=key, defaults={'window_start': d.row.window_start, 'count': d.row.count})


def clear(key: str) -> None:
    """Clears a key after a success."""
    VerifyAttempt.objects.filter(key=key).delete()


def hash_ip(ip: str, secret: str) -> str:
    return hashlib.sha256(f'{secret}:{ip}'.encode()).hexdigest()[:32]
