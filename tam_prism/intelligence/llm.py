"""Optional local-LLM helper (Ollama). AI is assistive only: it interprets, classifies, plans and
explains. It never produces numeric inputs, citations or the final TAM. If Ollama is not running,
every caller falls back to deterministic rules, so the app works fully offline."""
from __future__ import annotations

import json
import re

import requests

URL = "http://localhost:11434"


def available(timeout: float = 1.0) -> list[str]:
    try:
        r = requests.get(f"{URL}/api/tags", timeout=timeout)
        r.raise_for_status()
        return [m["name"] for m in r.json().get("models", [])]
    except Exception:
        return []


def generate(prompt: str, model: str, timeout: int = 90) -> str | None:
    try:
        r = requests.post(f"{URL}/api/generate", json={"model": model, "prompt": prompt, "stream": False,
                                                       "options": {"temperature": 0.1}}, timeout=timeout)
        r.raise_for_status()
        return (r.json().get("response") or "").strip() or None
    except Exception:
        return None


def generate_json(prompt: str, model: str) -> dict | None:
    """Ask for JSON and validate that it parses. Callers still validate the schema."""
    text = generate(prompt + "\nReturn ONLY a single JSON object, no prose.", model)
    if not text:
        return None
    m = re.search(r"\{.*\}", text, re.S)
    try:
        return json.loads(m.group(0)) if m else None
    except json.JSONDecodeError:
        return None
