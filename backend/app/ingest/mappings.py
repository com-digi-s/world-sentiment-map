from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
import csv
import json
from typing import Dict, List, Optional, Set, Tuple

import pycountry
import pycountry_convert

DATA_DIR = Path(__file__).resolve().parent / "data"

@dataclass(frozen=True)
class Country:
    fips2: str
    iso2: Optional[str]
    iso3: Optional[str]
    name: Optional[str]
    continent: Optional[str]

def _iso2_to_iso3(iso2: str) -> Optional[str]:
    try:
        c = pycountry.countries.get(alpha_2=iso2)
        return c.alpha_3 if c else None
    except Exception:
        return None

def _iso2_to_name(iso2: str) -> Optional[str]:
    try:
        c = pycountry.countries.get(alpha_2=iso2)
        return c.name if c else None
    except Exception:
        return None

def _iso2_to_continent(iso2: str) -> Optional[str]:
    # pycountry_convert expects ISO2
    try:
        cont_code = pycountry_convert.country_alpha2_to_continent_code(iso2)
        return pycountry_convert.convert_continent_code_to_continent_name(cont_code)
    except Exception:
        return None

def load_fips_to_iso2() -> Dict[str, Optional[str]]:
    """
    Uses the mysociety/gaze mapping file (FIPS 10-4 -> ISO 3166) copied into repo.
    """
    path = DATA_DIR / "fips-10-4-to-iso-country-codes.csv"
    mapping: Dict[str, Optional[str]] = {}
    with path.open("r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            fips = (row.get("FIPS 10-4") or "").strip()
            iso = (row.get("ISO 3166") or "").strip()
            mapping[fips] = iso if iso and iso != "-" else None
    return mapping

def build_country_lookup() -> Dict[str, Country]:
    f2i = load_fips_to_iso2()
    out: Dict[str, Country] = {}
    for fips, iso2 in f2i.items():
        if not fips:
            continue
        iso3 = _iso2_to_iso3(iso2) if iso2 else None
        name = _iso2_to_name(iso2) if iso2 else None
        cont = _iso2_to_continent(iso2) if iso2 else None
        out[fips] = Country(fips2=fips, iso2=iso2, iso3=iso3, name=name, continent=cont)
    return out

def load_region_groups() -> Dict[str, List[str]]:
    """
    Custom group definitions (ISO2 codes).
    Edit backend/app/ingest/data/region_groups.json to add your own.
    """
    path = DATA_DIR / "region_groups.json"
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)

def list_continents() -> List[str]:
    # standard output names from pycountry_convert
    return [
        "Africa",
        "Asia",
        "Europe",
        "North America",
        "Oceania",
        "South America",
        "Antarctica",
    ]
