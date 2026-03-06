from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import List, Optional, Tuple
import re

# --- Robust column selection helpers ---

def _pick(cols: List[str], preferred_idx: int, fallback_idx: int) -> str:
    try:
        v = cols[preferred_idx]
        if v is not None and v != "":
            return v
    except Exception:
        pass
    try:
        return cols[fallback_idx]
    except Exception:
        return ""

def parse_tone(tone_field: str) -> Optional[float]:
    """
    V2Tone / V1Tone looks like: "1.23,0.5,0.1,..."
    Tone is the first value (avg tone), range about -100..+100.
    """
    if not tone_field:
        return None
    try:
        first = tone_field.split(",")[0].strip()
        if first == "":
            return None
        return float(first)
    except Exception:
        return None

def parse_themes(theme_field: str, max_items: int = 50) -> List[str]:
    if not theme_field:
        return []
    items = [t.strip() for t in theme_field.split(";") if t.strip()]
    # reduce noise: ignore ultra-long theme strings (rare malformed)
    items = [t for t in items if len(t) <= 200]
    return items[:max_items]

def parse_entities(entity_field: str, max_items: int = 20) -> List[str]:
    if not entity_field:
        return []
    # GKG entities are usually ; separated plain names
    items = [e.strip() for e in entity_field.split(";") if e.strip()]
    # strip trailing metadata if any (some pipelines append , or ( )
    cleaned = []
    for e in items:
        e = e.strip('"').strip()
        # remove trailing count-like commas: "Name,3"
        if "," in e and re.match(r".+,\d+$", e):
            e = e.rsplit(",", 1)[0].strip()
        if e:
            cleaned.append(e[:200])
    # unique, preserve order
    seen = set()
    uniq = []
    for e in cleaned:
        if e not in seen:
            uniq.append(e)
            seen.add(e)
        if len(uniq) >= max_items:
            break
    return uniq

def parse_location_countries(loc_field: str) -> List[str]:
    """
    V2Locations entries separated by ';'
    Each entry is: type#fullname#countrycode#adm1#lat#lon#featureid
    We return a de-duplicated list of 2-char country codes (FIPS10-4).
    """
    if not loc_field:
        return []
    out = []
    seen = set()
    for entry in loc_field.split(";"):
        entry = entry.strip()
        if not entry:
            continue
        parts = entry.split("#")
        if len(parts) < 3:
            continue
        cc = parts[2].strip()
        if len(cc) != 2:
            continue
        if cc not in seen:
            out.append(cc)
            seen.add(cc)
    return out

def parse_v21date(v21: str) -> Optional[datetime]:
    """
    GKG2.1 V2.1DATE is YYYYMMDDHHMMSS
    """
    if not v21 or v21 == "0":
        return None
    try:
        dt = datetime.strptime(v21, "%Y%m%d%H%M%S")
        return dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None

def floor_to_hour(dt: datetime) -> datetime:
    return dt.replace(minute=0, second=0, microsecond=0)

def parse_url(cols: List[str]) -> Optional[str]:
    for col in cols:
        if not col or "http" not in col:
            continue
        m = re.search(r"https?://[^\s;|]+", col)
        if m:
            return m.group(0).rstrip(").,")
    return None

@dataclass
class ParsedRecord:
    hour_ts: datetime
    tone: float
    countries_fips: List[str]
    themes: List[str]
    persons: List[str]
    orgs: List[str]
    url: Optional[str]

def parse_gkg_row(cols: List[str], max_themes: int = 50, max_entities: int = 20) -> Optional[ParsedRecord]:
    """
    Works for GKG2.1 translation files.

    Likely indices:
      V2.1DATE: 1
      V2THEMES or V2ENHANCEDTHEMES: 8 (fallback 7)
      V2LOCATIONS or V2ENHANCEDLOCATIONS: 10 (fallback 9)
      V2PERSONS or V2ENHANCEDPERSONS: 12 (fallback 11)
      V2ORGANIZATIONS or V2ENHANCEDORGANIZATIONS: 14 (fallback 13)
      V2TONE or V2ENHANCEDTONE: 16 (fallback 15)
    """
    if len(cols) < 17:
        return None

    v21 = cols[1] if len(cols) > 1 else ""
    dt = parse_v21date(v21)
    if not dt:
        return None
    hour_ts = floor_to_hour(dt)

    tone_field = _pick(cols, 16, 15)
    tone = parse_tone(tone_field)
    if tone is None:
        return None

    themes_field = _pick(cols, 8, 7)
    loc_field = _pick(cols, 10, 9)
    persons_field = _pick(cols, 12, 11)
    orgs_field = _pick(cols, 14, 13)

    countries = parse_location_countries(loc_field)
    if not countries:
        return None

    themes = parse_themes(themes_field, max_items=max_themes)
    persons = parse_entities(persons_field, max_items=max_entities)
    orgs = parse_entities(orgs_field, max_items=max_entities)
    url = parse_url(cols)

    return ParsedRecord(
        hour_ts=hour_ts,
        tone=float(tone),
        countries_fips=countries,
        themes=themes,
        persons=persons,
        orgs=orgs,
        url=url,
    )
