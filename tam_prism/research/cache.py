"""Small request-signature cache with freshness metadata (blueprint 7.4)."""
from __future__ import annotations

import time

_STORE: dict[str, tuple[float, object]] = {}
TTL_SECONDS = 3600


def get(key: str):
    hit = _STORE.get(key)
    if hit and time.time() - hit[0] < TTL_SECONDS:
        return hit[1], int(time.time() - hit[0])
    return None, None


def put(key: str, value) -> None:
    _STORE[key] = (time.time(), value)


def clear() -> None:
    _STORE.clear()
