"""Optional local-LLM helper (Ollama).

Callers use it for two different jobs. Parsing and explanation fall back to deterministic
text when Ollama is down. Gathering (intelligence.gather) asks it to propose evidence
candidates from pages the user listed; those candidates are checked against the page text
and are not written into the model until the user accepts them. Ollama never runs the
TAM arithmetic."""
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


def generate(prompt: str, model: str, timeout: int = 90, num_predict: int | None = None,
             format_json: bool = False) -> str | None:
    options = {"temperature": 0.1}
    if num_predict:
        options["num_predict"] = num_predict
    payload = {"model": model, "prompt": prompt, "stream": False, "options": options}
    if format_json:
        payload["format"] = "json"
    try:
        r = requests.post(f"{URL}/api/generate", json=payload, timeout=timeout)
        r.raise_for_status()
        return (r.json().get("response") or "").strip() or None
    except Exception:
        return None


def json_objects(text: str) -> list[dict]:
    """Every JSON object in a reply. Small models often emit one object per finding."""
    if not text:
        return []
    decoder = json.JSONDecoder()
    out, i = [], 0
    while True:
        start = text.find("{", i)
        if start < 0:
            break
        try:
            obj, end = decoder.raw_decode(text, start)
        except json.JSONDecodeError:
            i = start + 1
            continue
        if isinstance(obj, dict):
            out.append(obj)
        i = end
    return out


def generate_json(prompt: str, model: str, num_predict: int | None = None) -> dict | None:
    """Ask for JSON and validate that it parses. Callers still validate the schema."""
    text = generate(prompt + "\nReturn ONLY a single JSON object, no prose.", model, num_predict=num_predict)
    if not text:
        return None
    m = re.search(r"\{.*\}", text, re.S)
    try:
        return json.loads(m.group(0)) if m else None
    except json.JSONDecodeError:
        return None
