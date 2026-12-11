"""Claude gather step for the second research pipeline.

The API key is sent on one request and is not written into the model, the research log,
or an error message. Current Claude models reject a temperature setting, so this request
does not send one. Up-front thinking is turned off so the token budget is the brief.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

import requests

_KEY = re.compile(r"sk-ant-[A-Za-z0-9_\-]+|sk-[A-Za-z0-9_\-]+")
_URL = "https://api.anthropic.com/v1/messages"
DEFAULT_MODEL = "claude-sonnet-5-5"


def load_local_env() -> None:
    """Read a local .env without overriding variables already set in the process."""
    if os.environ.get("ANTHROPIC_API_KEY"):
        return
    roots = [Path.cwd(), Path(__file__).resolve().parents[1], Path(__file__).resolve().parents[2]]
    for root in roots:
        path = root / ".env"
        if not path.is_file():
            continue
        for line in path.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            name, value = line.split("=", 1)
            name = name.strip()
            value = value.strip().strip('"').strip("'")
            if name and name not in os.environ:
                os.environ[name] = value
        return


def _public_error(text: str, key: str = "") -> str:
    cleaned = _KEY.sub("sk-…", text or "")
    if key:
        cleaned = cleaned.replace(key, "sk-…")
    return cleaned[:180]


def _brief_text(payload: dict) -> str:
    parts = []
    for block in payload.get("content") or []:
        if isinstance(block, dict) and block.get("type") == "text":
            parts.append(str(block.get("text") or "").strip())
    return "\n".join(part for part in parts if part).strip()


def complete(prompt: str, api_key: str, model: str = DEFAULT_MODEL, timeout: int = 120,
             system: str | None = None) -> tuple[str | None, str | None]:
    """Return (text, error). A blank key never reaches the network."""
    key = (api_key or "").strip()
    if not key:
        return None, "ANTHROPIC_API_KEY is not set."
    remote = (model or DEFAULT_MODEL).strip() or DEFAULT_MODEL
    from .findings import SYSTEM_PROMPT
    try:
        response = requests.post(
            _URL,
            headers={
                "x-api-key": key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": remote,
                "max_tokens": 4096,
                "system": system or SYSTEM_PROMPT,
                "messages": [{"role": "user", "content": prompt}],
                "thinking": {"type": "between_tools"},
                "output_config": {"effort": "medium"},
            },
            timeout=timeout,
        )
    except requests.Timeout:
        return None, "Claude did not respond in time."
    except requests.RequestException:
        return None, "Claude could not be reached."
    if response.status_code in (401, 403):
        return None, "Anthropic rejected the API key."
    if response.status_code != 200:
        detail = ""
        try:
            body = response.json()
            detail = str((body.get("error") or {}).get("message") or body.get("message") or "")
        except Exception:
            detail = ""
        message = f"Claude returned HTTP {response.status_code}."
        if detail:
            message = f"{message} {_public_error(detail, key)}"
        return None, message
    try:
        text = _brief_text(response.json())
    except (TypeError, ValueError):
        return None, "Claude returned no brief."
    return (text or None), (None if text else "Claude returned no brief.")
