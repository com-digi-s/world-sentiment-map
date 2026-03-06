from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

_DATA_PATH = Path(__file__).resolve().parent / "data" / "gdelt_theme_interpretations.json"


@lru_cache(maxsize=1)
def _theme_map() -> dict[str, str]:
    if not _DATA_PATH.exists():
        return {}
    try:
        payload = json.loads(_DATA_PATH.read_text(encoding="utf-8-sig"))
    except Exception:
        return {}
    themes = payload.get("themes") if isinstance(payload, dict) else None
    if not isinstance(themes, dict):
        return {}
    out: dict[str, str] = {}
    for key, value in themes.items():
        if isinstance(key, str) and isinstance(value, str):
            out[key] = value
    return out


def _fallback_label(theme: str) -> str:
    if not theme:
        return ""
    parts = theme.split("_")
    if len(parts) >= 3 and parts[0] == "WB" and parts[1].isdigit():
        parts = parts[2:]
    words = []
    for token in parts:
        if not token:
            continue
        if token.isdigit():
            words.append(token)
            continue
        words.append(token[:1].upper() + token[1:].lower())
    return " ".join(words) if words else theme


def theme_interpretation(theme: str) -> str:
    if not theme:
        return ""
    direct = _theme_map().get(theme)
    if direct:
        return direct
    return _fallback_label(theme)
