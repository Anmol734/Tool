"""Configuration loading. All sector / geography / method knowledge lives in config/*.json."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"


@lru_cache(maxsize=None)
def load(name: str) -> dict:
    with open(CONFIG_DIR / f"{name}.json", encoding="utf-8") as fh:
        return json.load(fh)


def methods() -> dict:
    return load("methodologies")


def industries() -> dict:
    return load("industries")


def geographies() -> dict:
    return load("geographies")


def source_routes() -> dict:
    return load("source_routes")
