from __future__ import annotations
import asyncio
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
import json
import logging
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Tuple
from uuid import uuid4

import httpx
import pandas as pd
from urllib.parse import urlparse
import pycountry

from ..config import settings
from .. import db
from .parser import parse_gkg_row
from .mappings import build_country_lookup
from .quality import validate_batch

LASTUPDATE_TRANSLATION_URL = "https://data.gdeltproject.org/gdeltv2/lastupdate-translation.txt"
logger = logging.getLogger(__name__)

_ISO2_SET = {c.alpha_2.lower() for c in pycountry.countries}
_TLD_MAP = {
    "uk": "GB",
}

_INGEST_RUN_LOCK = asyncio.Lock()
_INGEST_TASK_LOCK = asyncio.Lock()
_INGEST_TASK: asyncio.Task | None = None
_HISTORY_BACKFILL_TASK_LOCK = asyncio.Lock()
_HISTORY_BACKFILL_TASK: asyncio.Task | None = None
_LAST_ALREADY_INGESTED_LOG_BATCH: str | None = None
_LAST_ALREADY_INGESTED_LOG_AT: datetime | None = None

INGEST_STATUS: Dict[str, Any] = {
    "running": False,
    "phase": "idle",
    "last_start": None,
    "last_end": None,
    "last_error": None,
    "last_batch_id": None,
    "last_summary": None,
    "history_backfill": {
        "running": False,
        "hours": 0,
        "started_at": None,
        "ended_at": None,
        "processed_batches": 0,
        "total_batches": 0,
        "inserted_batches": 0,
        "skipped_batches": 0,
        "failed_batches": 0,
        "last_batch_id": None,
    },
}
CONTRACT_VERSION = 1

def _set_ingest_status(**kwargs: Any) -> None:
    INGEST_STATUS.update(kwargs)


def _set_history_backfill_status(**kwargs: Any) -> None:
    current = dict(INGEST_STATUS.get("history_backfill") or {})
    current.update(kwargs)
    INGEST_STATUS["history_backfill"] = current

def get_ingest_status() -> Dict[str, Any]:
    return dict(INGEST_STATUS)


def _should_log_already_ingested(batch_id: str) -> bool:
    global _LAST_ALREADY_INGESTED_LOG_BATCH, _LAST_ALREADY_INGESTED_LOG_AT
    now = datetime.now(timezone.utc)
    suppress_seconds = max(300, settings.poll_seconds * 5)
    if _LAST_ALREADY_INGESTED_LOG_BATCH != batch_id:
        _LAST_ALREADY_INGESTED_LOG_BATCH = batch_id
        _LAST_ALREADY_INGESTED_LOG_AT = now
        return True
    if _LAST_ALREADY_INGESTED_LOG_AT is None:
        _LAST_ALREADY_INGESTED_LOG_AT = now
        return True
    if (now - _LAST_ALREADY_INGESTED_LOG_AT).total_seconds() >= suppress_seconds:
        _LAST_ALREADY_INGESTED_LOG_AT = now
        return True
    return False

@dataclass
class UpdateInfo:
    batch_id: str
    url: str
    size: int
    md5: str

def _parse_lastupdate(text: str) -> Optional[UpdateInfo]:
    """
    lastupdate-translation.txt contains multiple lines; choose the latest translation.gkg file.
    Each line includes size, md5, url.
    """
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    # find line that contains translation.gkg.csv.zip
    cand = None
    for ln in lines:
        if "translation.gkg.csv.zip" in ln:
            cand = ln
            break
    if not cand:
        return None

    # Extract URL
    m = re.search(r"(https?://\S+)", cand)
    if not m:
        return None
    url = m.group(1)
    # Some servers append "Read" in HTML snippets; trim any trailing non-zip chars
    if ".zip" in url:
        url = url[: url.index(".zip") + 4]

    parts = cand.split()
    # Typical: <timestamp> <name> <size> <md5> <url>
    batch_id = parts[0]
    size = 0
    md5 = ""
    try:
        size = int(parts[2])
        md5 = parts[3]
    except Exception:
        pass
    return UpdateInfo(batch_id=batch_id, url=url, size=size, md5=md5)

@db.with_read_lock
def _batch_exists(batch_id: str) -> bool:
    con = db.connect()
    try:
        res = con.execute("SELECT 1 FROM ingestion_batches WHERE batch_id = ? LIMIT 1", [batch_id]).fetchone()
        return res is not None
    finally:
        con.close()

@db.with_lock
def _record_batch(info: UpdateInfo) -> None:
    con = db.connect()
    try:
        con.execute(
            """
            INSERT INTO ingestion_batches(batch_id, file_url, md5, size)
            VALUES (?, ?, ?, ?)
            ON CONFLICT (batch_id) DO NOTHING
            """,
            [info.batch_id, info.url, info.md5, info.size],
        )
    finally:
        con.close()


@db.with_lock
def _record_stage_event(batch_id: Optional[str], stage: str, status: str, detail: Optional[dict] = None) -> None:
    con = db.connect()
    try:
        con.execute(
            """
            INSERT INTO ingestion_stage_events(event_id, batch_id, stage, status, detail_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                str(uuid4()),
                batch_id,
                stage,
                status,
                json.dumps(detail or {}, ensure_ascii=False),
            ],
        )
    finally:
        con.close()

@db.with_read_lock
def _latest_batch_id() -> Optional[str]:
    con = db.connect()
    try:
        row = con.execute("SELECT batch_id FROM ingestion_batches ORDER BY ingested_at DESC LIMIT 1").fetchone()
        return row[0] if row else None
    finally:
        con.close()

@db.with_lock
def _upsert_countries(country_lookup) -> None:
    con = db.connect()
    try:
        rows = []
        for fips, c in country_lookup.items():
            rows.append((c.fips2, c.iso2, c.iso3, c.name, c.continent))
        df = pd.DataFrame(rows, columns=["fips2", "iso2", "iso3", "name", "continent"])
        con.register("df_countries", df)
        con.execute("""
            INSERT INTO countries
            SELECT * FROM df_countries
            ON CONFLICT (fips2) DO UPDATE SET
                iso2=excluded.iso2,
                iso3=excluded.iso3,
                name=excluded.name,
                continent=excluded.continent
        """)
        con.unregister("df_countries")
    finally:
        con.close()

@db.with_lock
def _upsert_aggregates(country_df: pd.DataFrame, theme_df: pd.DataFrame, entity_df: pd.DataFrame) -> None:
    con = db.connect()
    try:
        if len(country_df) > 0:
            con.register("df_country", country_df)
            con.execute("""
                INSERT INTO country_hour
                SELECT * FROM df_country
                ON CONFLICT (hour_ts, iso2) DO UPDATE SET
                    mentions=country_hour.mentions + excluded.mentions,
                    tone_sum=country_hour.tone_sum + excluded.tone_sum
            """)
            con.unregister("df_country")

        if len(theme_df) > 0:
            con.register("df_theme", theme_df)
            con.execute("""
                INSERT INTO theme_hour
                SELECT * FROM df_theme
                ON CONFLICT (hour_ts, iso2, theme) DO UPDATE SET
                    mentions=theme_hour.mentions + excluded.mentions,
                    tone_sum=theme_hour.tone_sum + excluded.tone_sum
            """)
            con.unregister("df_theme")

        if len(entity_df) > 0:
            con.register("df_entity", entity_df)
            con.execute("""
                INSERT INTO entity_hour
                SELECT * FROM df_entity
                ON CONFLICT (hour_ts, iso2, entity_type, entity) DO UPDATE SET
                    mentions=entity_hour.mentions + excluded.mentions,
                    tone_sum=entity_hour.tone_sum + excluded.tone_sum
            """)
            con.unregister("df_entity")
    finally:
        con.close()

@db.with_lock
def _upsert_theme_articles(article_df: pd.DataFrame) -> None:
    if len(article_df) == 0:
        return
    con = db.connect()
    try:
        con.register("df_article", article_df)
        con.execute("""
            INSERT INTO theme_article
            SELECT * FROM df_article
            ON CONFLICT (hour_ts, iso2, theme, url) DO UPDATE SET
                tone_sum=COALESCE(theme_article.tone_sum, 0) + COALESCE(excluded.tone_sum, 0),
                mentions=COALESCE(theme_article.mentions, 0) + COALESCE(excluded.mentions, 0)
        """)
        con.unregister("df_article")
    finally:
        con.close()

@db.with_lock
def _upsert_entity_articles(article_df: pd.DataFrame) -> None:
    if len(article_df) == 0:
        return
    con = db.connect()
    try:
        con.register("df_entity_article", article_df)
        con.execute("""
            INSERT INTO entity_article
            SELECT * FROM df_entity_article
            ON CONFLICT (hour_ts, iso2, entity_type, entity, url) DO UPDATE SET
                tone_sum=COALESCE(entity_article.tone_sum, 0) + COALESCE(excluded.tone_sum, 0),
                mentions=COALESCE(entity_article.mentions, 0) + COALESCE(excluded.mentions, 0)
        """)
        con.unregister("df_entity_article")
    finally:
        con.close()

def _source_from_url(url: str) -> str:
    try:
        host = urlparse(url).netloc
        return host.lower()
    except Exception:
        return ""

def _source_country_from_url(url: str) -> str:
    try:
        host = urlparse(url).netloc
        if not host:
            return ""
        host = host.split(":")[0].lower()
        parts = host.split(".")
        if len(parts) < 2:
            return ""
        tld = parts[-1]
        if len(tld) != 2:
            return ""
        if tld in _TLD_MAP:
            return _TLD_MAP[tld]
        if tld in _ISO2_SET:
            return tld.upper()
        return ""
    except Exception:
        return ""
async def fetch_latest_update(client: httpx.AsyncClient) -> Optional[UpdateInfo]:
    r = await client.get(LASTUPDATE_TRANSLATION_URL, timeout=20.0)
    r.raise_for_status()
    return _parse_lastupdate(r.text)

async def download_zip(client: httpx.AsyncClient, url: str, out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    async with client.stream("GET", url, timeout=60.0) as resp:
        resp.raise_for_status()
        with out_path.open("wb") as f:
            async for chunk in resp.aiter_bytes():
                f.write(chunk)


def _is_ssl_verification_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return (
        "certificate_verify_failed" in msg
        or "hostname mismatch" in msg
        or "certificate verify failed" in msg
    )


async def _fetch_latest_update_resilient() -> Optional[UpdateInfo]:
    verify_options: List[Any] = []
    primary_verify: Any = settings.gdelt_ca_bundle or settings.gdelt_ssl_verify
    verify_options.append(primary_verify)
    if primary_verify is not False and settings.gdelt_allow_insecure_fallback:
        verify_options.append(False)

    last_exc: Exception | None = None
    used_insecure = False
    for verify in verify_options:
        try:
            async with httpx.AsyncClient(follow_redirects=True, verify=verify) as client:
                info = await fetch_latest_update(client)
                if used_insecure:
                    logger.warning("Fell back to insecure SSL mode for GDELT endpoint due to certificate validation errors.")
                return info
        except Exception as exc:
            last_exc = exc
            if verify is not False and _is_ssl_verification_error(exc):
                used_insecure = True
                continue
            raise
    if last_exc:
        raise last_exc
    return None


async def _download_zip_resilient(url: str, out_path: Path) -> None:
    verify_options: List[Any] = []
    primary_verify: Any = settings.gdelt_ca_bundle or settings.gdelt_ssl_verify
    verify_options.append(primary_verify)
    if primary_verify is not False and settings.gdelt_allow_insecure_fallback:
        verify_options.append(False)

    last_exc: Exception | None = None
    used_insecure = False
    for verify in verify_options:
        try:
            async with httpx.AsyncClient(follow_redirects=True, verify=verify) as client:
                await download_zip(client, url, out_path)
                if used_insecure:
                    logger.warning("Downloaded GDELT batch with insecure SSL fallback due to certificate validation errors.")
                return
        except Exception as exc:
            last_exc = exc
            if verify is not False and _is_ssl_verification_error(exc):
                used_insecure = True
                continue
            raise
    if last_exc:
        raise last_exc

def _batch_id_to_dt(batch_id: str) -> Optional[datetime]:
    try:
        return datetime.strptime(batch_id[:14], "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    except Exception:
        return None

async def _ensure_latest_zip() -> Optional[Path]:
    batch_id = _latest_batch_id()
    cache_dir = Path(settings.cache_dir)
    if batch_id:
        zip_path = cache_dir / f"{batch_id}.translation.gkg.csv.zip"
        if zip_path.exists():
            return zip_path
    info = await _fetch_latest_update_resilient()
    if not info:
        return None
    zip_path = cache_dir / f"{info.batch_id}.translation.gkg.csv.zip"
    if not zip_path.exists():
        await _download_zip_resilient(info.url, zip_path)
    return zip_path

async def backfill_theme_articles(theme: str, iso2s: List[str], hours: int, limit: int = 200) -> dict:
    """
    Scan the latest cached GKG zip and backfill theme_article rows for a specific theme.
    """
    db.init_db()
    if not theme:
        return {"inserted": 0}
    hours = min(hours, settings.backfill_max_hours)
    info = await _fetch_latest_update_resilient()
    if not info:
        return {"inserted": 0}
    latest_dt = _batch_id_to_dt(info.batch_id)
    if not latest_dt:
        return {"inserted": 0}

    steps = int((hours * 60) / max(settings.gdelt_batch_minutes, 1)) + 1
    cache_dir = Path(settings.cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)

    base = theme.split(",", 1)[0] if "," in theme else ""
    tmin = datetime.now(timezone.utc) - timedelta(hours=hours)
    country_lookup = build_country_lookup()
    iso2set = {x.upper() for x in iso2s}

    rows: List[Tuple[datetime, str, str, str, str, str, float, int]] = []
    seen = set()

    for i in range(steps):
        dt = latest_dt - timedelta(minutes=settings.gdelt_batch_minutes * i)
        batch_id = dt.strftime("%Y%m%d%H%M%S")
        zip_path = cache_dir / f"{batch_id}.translation.gkg.csv.zip"
        existed = zip_path.exists()
        if not existed:
            url = f"https://data.gdeltproject.org/gdeltv2/{batch_id}.translation.gkg.csv.zip"
            try:
                await _download_zip_resilient(url, zip_path)
            except Exception:
                continue

        try:
            rows.extend(
                await asyncio.to_thread(
                    _collect_theme_rows_from_zip,
                    zip_path=zip_path,
                    theme=theme,
                    base=base,
                    tmin=tmin,
                    iso2set=iso2set,
                    country_lookup=country_lookup,
                    max_rows=limit - len(rows),
                    seen=seen,
                )
            )
        finally:
            if not existed and not settings.backfill_keep_zips:
                try:
                    zip_path.unlink(missing_ok=True)
                except Exception:
                    pass
        if len(rows) >= limit:
            break

    if rows:
        df = pd.DataFrame(
            rows,
            columns=["hour_ts", "iso2", "theme", "url", "source", "source_country", "tone_sum", "mentions"],
        )
        _upsert_theme_articles(df)
    return {"inserted": len(rows), "hours": hours}

def _collect_theme_rows_from_zip(
    *,
    zip_path: Path,
    theme: str,
    base: str,
    tmin: datetime,
    iso2set: set[str],
    country_lookup,
    max_rows: int,
    seen: set[Tuple[datetime, str, str, str]],
) -> List[Tuple[datetime, str, str, str, str, str, float, int]]:
    import io
    import zipfile

    if max_rows <= 0:
        return []

    out: List[Tuple[datetime, str, str, str, str, str, float, int]] = []
    with zipfile.ZipFile(zip_path, "r") as z:
        names = [n for n in z.namelist() if n.lower().endswith(".csv")]
        if not names:
            names = z.namelist()
        target = names[0]
        with z.open(target, "r") as raw:
            for line in io.TextIOWrapper(raw, encoding="utf-8", errors="replace"):
                line = line.rstrip("\n")
                if not line:
                    continue
                cols = line.split("\t")
                rec = parse_gkg_row(cols, max_themes=settings.max_themes_per_doc, max_entities=settings.max_entities_per_doc)
                if rec is None or rec.hour_ts < tmin or not rec.url or not rec.themes:
                    continue

                matched = [t for t in rec.themes if t == theme or (base and t.startswith(base + ","))]
                if not matched:
                    continue

                rec_iso2s = []
                for fips in rec.countries_fips:
                    c = country_lookup.get(fips)
                    if c and c.iso2:
                        rec_iso2s.append(c.iso2)
                rec_iso2s = [x for x in dict.fromkeys(rec_iso2s) if x.upper() in iso2set]
                if not rec_iso2s:
                    continue

                source = _source_from_url(rec.url)
                source_country = _source_country_from_url(rec.url)
                for iso2 in rec_iso2s:
                    for matched_theme in matched:
                        key = (rec.hour_ts, iso2, matched_theme, rec.url)
                        if key in seen:
                            continue
                        seen.add(key)
                        out.append((rec.hour_ts, iso2, matched_theme, rec.url, source, source_country, rec.tone, 1))
                        if len(out) >= max_rows:
                            return out

    return out

def _aggregate_from_zip(zip_path: Path, country_lookup) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, int]:
    """
    Reads the zipped GKG file and aggregates:
      - country_hour: (hour_ts, iso2)
      - theme_hour: (hour_ts, iso2, theme)
      - entity_hour: (hour_ts, iso2, entity_type, entity)
    Returns dataframes and number of parsed rows.
    """
    import zipfile
    import io

    # dicts: key -> (mentions, tone_sum)
    country_acc = defaultdict(lambda: [0, 0.0])
    theme_acc = defaultdict(lambda: [0, 0.0])
    entity_acc = defaultdict(lambda: [0, 0.0])

    parsed_rows = 0
    article_rows: List[Tuple[datetime, str, str, str, str, str, float, int]] = []
    theme_seen: set[Tuple[str, str, str]] = set()  # (iso2, theme, url)
    theme_counts: Dict[Tuple[str, str], int] = defaultdict(int)  # (iso2, theme)
    entity_article_rows: List[Tuple[datetime, str, str, str, str, str, str, float, int]] = []
    entity_seen: set[Tuple[str, str, str, str]] = set()  # (iso2, entity_type, entity, url)
    entity_counts: Dict[Tuple[str, str, str], int] = defaultdict(int)  # (iso2, entity_type, entity)

    with zipfile.ZipFile(zip_path, "r") as z:
        names = [n for n in z.namelist() if n.lower().endswith(".csv")]
        if not names:
            names = z.namelist()
        target = names[0]
        with z.open(target, "r") as raw:
            # GKG is tab-delimited UTF-8
            for line in io.TextIOWrapper(raw, encoding="utf-8", errors="replace"):
                line = line.rstrip("\n")
                if not line:
                    continue
                cols = line.split("\t")
                rec = parse_gkg_row(cols, max_themes=settings.max_themes_per_doc, max_entities=settings.max_entities_per_doc)
                if rec is None:
                    continue
                parsed_rows += 1

                # Map countries
                iso2s = []
                for fips in rec.countries_fips:
                    c = country_lookup.get(fips)
                    if c and c.iso2:
                        iso2s.append(c.iso2)

                if not iso2s:
                    continue

                # de-duplicate within record
                iso2s = list(dict.fromkeys(iso2s))
                tone = rec.tone

                # country aggregation
                for iso2 in iso2s:
                    key = (rec.hour_ts, iso2)
                    country_acc[key][0] += 1
                    country_acc[key][1] += tone

                # theme aggregation
                if rec.themes:
                    for iso2 in iso2s:
                        for theme in rec.themes:
                            key = (rec.hour_ts, iso2, theme)
                            theme_acc[key][0] += 1
                            theme_acc[key][1] += tone

                # entity aggregation
                for iso2 in iso2s:
                    for person in rec.persons:
                        key = (rec.hour_ts, iso2, "person", person)
                        entity_acc[key][0] += 1
                        entity_acc[key][1] += tone
                    for org in rec.orgs:
                        key = (rec.hour_ts, iso2, "org", org)
                        entity_acc[key][0] += 1
                        entity_acc[key][1] += tone

                # article urls per theme (limited per batch)
                if rec.url and rec.themes and len(article_rows) < settings.max_article_urls_per_batch:
                    source = _source_from_url(rec.url)
                    source_country = _source_country_from_url(rec.url)
                    for iso2 in iso2s:
                        for theme in rec.themes:
                            if len(article_rows) >= settings.max_article_urls_per_batch:
                                break
                            tkey = (iso2, theme)
                            if theme_counts[tkey] >= settings.max_article_urls_per_theme:
                                continue
                            tuniq = (iso2, theme, rec.url)
                            if tuniq in theme_seen:
                                continue
                            theme_seen.add(tuniq)
                            theme_counts[tkey] += 1
                            article_rows.append((rec.hour_ts, iso2, theme, rec.url, source, source_country, tone, 1))
                        if len(article_rows) >= settings.max_article_urls_per_batch:
                            break

                # article urls per entity (limited per batch)
                if rec.url and (rec.persons or rec.orgs) and len(entity_article_rows) < settings.max_article_urls_per_batch:
                    source = _source_from_url(rec.url)
                    source_country = _source_country_from_url(rec.url)
                    for iso2 in iso2s:
                        for person in rec.persons:
                            ekey = (iso2, "person", person)
                            if entity_counts[ekey] >= settings.max_article_urls_per_entity:
                                continue
                            euniq = (iso2, "person", person, rec.url)
                            if euniq in entity_seen:
                                continue
                            article_key = (rec.hour_ts, iso2, "person", person, rec.url)
                            entity_seen.add(euniq)
                            entity_counts[ekey] += 1
                            entity_article_rows.append((rec.hour_ts, iso2, "person", person, rec.url, source, source_country, tone, 1))
                        for org in rec.orgs:
                            ekey = (iso2, "org", org)
                            if entity_counts[ekey] >= settings.max_article_urls_per_entity:
                                continue
                            euniq = (iso2, "org", org, rec.url)
                            if euniq in entity_seen:
                                continue
                            article_key = (rec.hour_ts, iso2, "org", org, rec.url)
                            entity_seen.add(euniq)
                            entity_counts[ekey] += 1
                            entity_article_rows.append((rec.hour_ts, iso2, "org", org, rec.url, source, source_country, tone, 1))

    # Convert to dataframes
    country_rows = [(k[0], k[1], v[0], v[1]) for k, v in country_acc.items()]
    theme_rows = [(k[0], k[1], k[2], v[0], v[1]) for k, v in theme_acc.items()]
    entity_rows = [(k[0], k[1], k[2], k[3], v[0], v[1]) for k, v in entity_acc.items()]

    country_df = pd.DataFrame(country_rows, columns=["hour_ts", "iso2", "mentions", "tone_sum"])
    theme_df = pd.DataFrame(theme_rows, columns=["hour_ts", "iso2", "theme", "mentions", "tone_sum"])
    entity_df = pd.DataFrame(entity_rows, columns=["hour_ts", "iso2", "entity_type", "entity", "mentions", "tone_sum"])
    article_df = pd.DataFrame(
        article_rows,
        columns=["hour_ts", "iso2", "theme", "url", "source", "source_country", "tone_sum", "mentions"],
    )
    entity_article_df = pd.DataFrame(
        entity_article_rows,
        columns=["hour_ts", "iso2", "entity_type", "entity", "url", "source", "source_country", "tone_sum", "mentions"],
    )

    return country_df, theme_df, entity_df, article_df, entity_article_df, parsed_rows


@db.with_lock
def _upsert_daily_aggregates(country_df: pd.DataFrame, theme_df: pd.DataFrame, entity_df: pd.DataFrame) -> None:
    con = db.connect()
    try:
        if len(country_df) > 0:
            con.register("df_country", country_df)
            con.execute(
                """
                INSERT INTO country_day
                SELECT CAST(hour_ts AS DATE) AS day_ts, iso2, SUM(mentions) AS mentions, SUM(tone_sum) AS tone_sum
                FROM df_country
                GROUP BY 1,2
                ON CONFLICT (day_ts, iso2) DO UPDATE SET
                    mentions=country_day.mentions + excluded.mentions,
                    tone_sum=country_day.tone_sum + excluded.tone_sum
                """
            )
            con.unregister("df_country")

        if len(theme_df) > 0:
            con.register("df_theme", theme_df)
            con.execute(
                """
                INSERT INTO theme_day
                SELECT CAST(hour_ts AS DATE) AS day_ts, iso2, theme, SUM(mentions) AS mentions, SUM(tone_sum) AS tone_sum
                FROM df_theme
                GROUP BY 1,2,3
                ON CONFLICT (day_ts, iso2, theme) DO UPDATE SET
                    mentions=theme_day.mentions + excluded.mentions,
                    tone_sum=theme_day.tone_sum + excluded.tone_sum
                """
            )
            con.unregister("df_theme")

        if len(entity_df) > 0:
            con.register("df_entity", entity_df)
            con.execute(
                """
                INSERT INTO entity_day
                SELECT CAST(hour_ts AS DATE) AS day_ts, iso2, entity_type, entity, SUM(mentions) AS mentions, SUM(tone_sum) AS tone_sum
                FROM df_entity
                GROUP BY 1,2,3,4
                ON CONFLICT (day_ts, iso2, entity_type, entity) DO UPDATE SET
                    mentions=entity_day.mentions + excluded.mentions,
                    tone_sum=entity_day.tone_sum + excluded.tone_sum
                """
            )
            con.unregister("df_entity")
    finally:
        con.close()


@db.with_lock
def _record_quality(batch_id: str, report: dict) -> None:
    stats = report.get("statistics", {}) if isinstance(report, dict) else {}
    con = db.connect()
    try:
        con.execute(
            """
            INSERT INTO ingestion_quality(batch_id, success, evaluated_expectations, unsuccessful_expectations, report_json)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT (batch_id) DO UPDATE SET
                success=excluded.success,
                evaluated_expectations=excluded.evaluated_expectations,
                unsuccessful_expectations=excluded.unsuccessful_expectations,
                report_json=excluded.report_json,
                created_at=now()
            """,
            [
                batch_id,
                bool(report.get("success")),
                int(stats.get("evaluated_expectations") or 0),
                int(stats.get("unsuccessful_expectations") or 0),
                json.dumps(report, ensure_ascii=False),
            ],
        )
    finally:
        con.close()


@db.with_lock
def _record_contract(
    *,
    batch_id: str,
    parsed_rows: int,
    country_rows: int,
    theme_rows: int,
    entity_rows: int,
    quality_report: dict,
) -> None:
    con = db.connect()
    try:
        con.execute(
            """
            INSERT INTO ingestion_contract(
                batch_id, contract_version, parsed_rows, country_rows, theme_rows, entity_rows, quality_success, quality_report_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (batch_id) DO UPDATE SET
                contract_version=excluded.contract_version,
                parsed_rows=excluded.parsed_rows,
                country_rows=excluded.country_rows,
                theme_rows=excluded.theme_rows,
                entity_rows=excluded.entity_rows,
                quality_success=excluded.quality_success,
                quality_report_json=excluded.quality_report_json,
                created_at=now()
            """,
            [
                batch_id,
                CONTRACT_VERSION,
                int(parsed_rows),
                int(country_rows),
                int(theme_rows),
                int(entity_rows),
                bool(quality_report.get("success")),
                json.dumps(quality_report, ensure_ascii=False),
            ],
        )
    finally:
        con.close()


@db.with_read_lock
def _contract_is_ready(batch_id: str) -> bool:
    con = db.connect()
    try:
        row = con.execute(
            "SELECT quality_success FROM ingestion_contract WHERE batch_id = ? LIMIT 1",
            [batch_id],
        ).fetchone()
        return bool(row and row[0])
    finally:
        con.close()

def _store_aggregates(
    *,
    country_df: pd.DataFrame,
    theme_df: pd.DataFrame,
    entity_df: pd.DataFrame,
    article_df: pd.DataFrame,
    entity_article_df: pd.DataFrame,
    info: UpdateInfo,
    parsed_rows: int,
) -> dict:
    if not _contract_is_ready(info.batch_id):
        raise RuntimeError("Ingestion contract not satisfied for persist stage")
    _upsert_aggregates(country_df, theme_df, entity_df)
    _upsert_daily_aggregates(country_df, theme_df, entity_df)
    _upsert_theme_articles(article_df)
    _upsert_entity_articles(entity_article_df)
    _record_batch(info)
    return {
        "batch_id": info.batch_id,
        "file_url": info.url,
        "parsed_rows": parsed_rows,
        "countries_rows": int(len(country_df)),
        "themes_rows": int(len(theme_df)),
        "entities_rows": int(len(entity_df)),
        "ingested_at": datetime.now(timezone.utc).isoformat(),
    }


async def _stage_discover_latest_batch() -> Optional[UpdateInfo]:
    return await _fetch_latest_update_resilient()


async def _stage_download_batch(info: UpdateInfo) -> Path:
    cache_dir = Path(settings.cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    zip_path = cache_dir / f"{info.batch_id}.translation.gkg.csv.zip"
    await _download_zip_resilient(info.url, zip_path)
    return zip_path


async def _stage_aggregate_batch(zip_path: Path, country_lookup) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, int]:
    return await asyncio.to_thread(_aggregate_from_zip, zip_path, country_lookup)


def _stage_validate_batch(
    *,
    parsed_rows: int,
    country_df: pd.DataFrame,
    theme_df: pd.DataFrame,
    entity_df: pd.DataFrame,
) -> dict:
    return validate_batch(
        parsed_rows=parsed_rows,
        country_df=country_df,
        theme_df=theme_df,
        entity_df=entity_df,
        min_rows=settings.dq_min_parsed_rows,
        max_rows=settings.dq_max_parsed_rows,
    )


async def _stage_persist_batch(
    *,
    country_df: pd.DataFrame,
    theme_df: pd.DataFrame,
    entity_df: pd.DataFrame,
    article_df: pd.DataFrame,
    entity_article_df: pd.DataFrame,
    info: UpdateInfo,
    parsed_rows: int,
) -> dict:
    return await asyncio.to_thread(
        _store_aggregates,
        country_df=country_df,
        theme_df=theme_df,
        entity_df=entity_df,
        article_df=article_df,
        entity_article_df=entity_article_df,
        info=info,
        parsed_rows=parsed_rows,
    )

async def ingest_once(*, broadcast=None) -> Optional[dict]:
    """
    Fetch lastupdate, download latest GKG translation file if new, ingest aggregates into DB.
    Returns a summary dict if ingested, else None.
    """
    async with _INGEST_RUN_LOCK:
        start = datetime.now(timezone.utc).isoformat()
        _set_ingest_status(running=True, phase="init", last_start=start, last_error=None)
        current_batch_id: Optional[str] = None
        try:
            db.init_db()
            country_lookup = build_country_lookup()
            _upsert_countries(country_lookup)

            _set_ingest_status(phase="discover")
            _record_stage_event(None, "discover", "started")
            info = await _stage_discover_latest_batch()
            if not info:
                _record_stage_event(None, "discover", "no_update")
                _set_ingest_status(running=False, phase="no_update", last_end=datetime.now(timezone.utc).isoformat())
                return None
            current_batch_id = info.batch_id
            _set_ingest_status(last_batch_id=info.batch_id)
            if _batch_exists(info.batch_id):
                if _should_log_already_ingested(info.batch_id):
                    _record_stage_event(info.batch_id, "discover", "already_ingested", {"file_url": info.url})
                    _record_stage_event(info.batch_id, "complete", "skipped", {"reason": "already_ingested"})
                _set_ingest_status(running=False, phase="already_ingested", last_end=datetime.now(timezone.utc).isoformat())
                return None
            _record_stage_event(info.batch_id, "discover", "success", {"file_url": info.url})

            _set_ingest_status(phase="downloading")
            _record_stage_event(info.batch_id, "download", "started", {"file_url": info.url})
            zip_path = await _stage_download_batch(info)
            _record_stage_event(info.batch_id, "download", "success", {"zip_path": str(zip_path)})

            _set_ingest_status(phase="aggregating")
            _record_stage_event(info.batch_id, "aggregate", "started")
            country_df, theme_df, entity_df, article_df, entity_article_df, parsed_rows = await _stage_aggregate_batch(
                zip_path, country_lookup
            )
            _record_stage_event(
                info.batch_id,
                "aggregate",
                "success",
                {
                    "parsed_rows": int(parsed_rows),
                    "country_rows": int(len(country_df)),
                    "theme_rows": int(len(theme_df)),
                    "entity_rows": int(len(entity_df)),
                },
            )
            _set_ingest_status(phase="validating")
            _record_stage_event(info.batch_id, "validate", "started")
            quality_report = _stage_validate_batch(
                parsed_rows=parsed_rows,
                country_df=country_df,
                theme_df=theme_df,
                entity_df=entity_df,
            )
            await asyncio.to_thread(_record_quality, info.batch_id, quality_report)
            await asyncio.to_thread(
                _record_contract,
                batch_id=info.batch_id,
                parsed_rows=parsed_rows,
                country_rows=int(len(country_df)),
                theme_rows=int(len(theme_df)),
                entity_rows=int(len(entity_df)),
                quality_report=quality_report,
            )
            if quality_report.get("success", False):
                _record_stage_event(info.batch_id, "validate", "success", quality_report.get("statistics", {}))
            else:
                _record_stage_event(info.batch_id, "validate", "failed", quality_report.get("statistics", {}))
                raise RuntimeError("Data quality validation failed")

            _set_ingest_status(phase="saving")
            _record_stage_event(info.batch_id, "persist", "started")
            summary = await _stage_persist_batch(
                country_df=country_df,
                theme_df=theme_df,
                entity_df=entity_df,
                article_df=article_df,
                entity_article_df=entity_article_df,
                info=info,
                parsed_rows=parsed_rows,
            )
            summary["quality"] = quality_report.get("statistics", {})
            _record_stage_event(info.batch_id, "persist", "success", summary)

            _set_ingest_status(
                running=False,
                phase="complete",
                last_end=datetime.now(timezone.utc).isoformat(),
                last_summary=summary,
                last_batch_id=info.batch_id,
            )
            _record_stage_event(info.batch_id, "complete", "success", {"ingested_at": summary.get("ingested_at")})

            if broadcast:
                await broadcast({"type": "batch_ingested", "summary": summary})
            return summary
        except Exception as e:
            _record_stage_event(current_batch_id, "ingest", "error", {"error": str(e)})
            _set_ingest_status(
                running=False,
                phase="error",
                last_end=datetime.now(timezone.utc).isoformat(),
                last_error=str(e),
            )
            raise

async def start_ingest_task(*, broadcast=None) -> Tuple[bool, Dict[str, Any]]:
    global _INGEST_TASK
    async with _INGEST_TASK_LOCK:
        if _INGEST_RUN_LOCK.locked():
            return False, get_ingest_status()
        if _INGEST_TASK and not _INGEST_TASK.done():
            return False, get_ingest_status()

        async def _runner() -> None:
            try:
                await ingest_once(broadcast=broadcast)
            except Exception:
                logger.exception("Manual ingest task failed")

        _INGEST_TASK = asyncio.create_task(_runner())
        return True, get_ingest_status()


async def backfill_history(hours: int, *, broadcast=None) -> Dict[str, Any]:
    """
    Backfill aggregate history by processing previous GDELT translation batches.
    This is intended to populate longer lookback windows (e.g. 1 month).
    """
    hours = max(1, min(int(hours), settings.history_backfill_max_hours))
    _set_history_backfill_status(
        running=True,
        hours=hours,
        started_at=datetime.now(timezone.utc).isoformat(),
        ended_at=None,
        processed_batches=0,
        total_batches=0,
        inserted_batches=0,
        skipped_batches=0,
        failed_batches=0,
        last_batch_id=None,
    )

    inserted = 0
    skipped = 0
    failed = 0
    processed = 0
    total = 0

    try:
        db.init_db()
        country_lookup = build_country_lookup()
        _upsert_countries(country_lookup)

        info = await _fetch_latest_update_resilient()
        if not info:
            result = {"hours": hours, "processed": 0, "inserted": 0, "skipped": 0, "failed": 0}
            _set_history_backfill_status(running=False, ended_at=datetime.now(timezone.utc).isoformat())
            return result

        latest_dt = _batch_id_to_dt(info.batch_id)
        if not latest_dt:
            result = {"hours": hours, "processed": 0, "inserted": 0, "skipped": 0, "failed": 0}
            _set_history_backfill_status(running=False, ended_at=datetime.now(timezone.utc).isoformat())
            return result

        # Start at i=1 so the latest batch is left to normal ingest flow.
        total = int((hours * 60) / max(settings.gdelt_batch_minutes, 1))
        _set_history_backfill_status(total_batches=total)

        cache_dir = Path(settings.cache_dir)
        cache_dir.mkdir(parents=True, exist_ok=True)

        for i in range(1, total + 1):
            dt = latest_dt - timedelta(minutes=settings.gdelt_batch_minutes * i)
            batch_id = dt.strftime("%Y%m%d%H%M%S")
            processed += 1
            _set_history_backfill_status(
                processed_batches=processed,
                inserted_batches=inserted,
                skipped_batches=skipped,
                failed_batches=failed,
                last_batch_id=batch_id,
            )

            if _batch_exists(batch_id):
                skipped += 1
                continue

            url = f"https://data.gdeltproject.org/gdeltv2/{batch_id}.translation.gkg.csv.zip"
            zip_path = cache_dir / f"{batch_id}.translation.gkg.csv.zip"
            existed = zip_path.exists()
            try:
                async with _INGEST_RUN_LOCK:
                    if _batch_exists(batch_id):
                        skipped += 1
                        continue

                    _record_stage_event(batch_id, "backfill", "started", {"hours": hours})
                    if not existed:
                        await _download_zip_resilient(url, zip_path)

                    file_size = int(zip_path.stat().st_size) if zip_path.exists() else 0
                    hist_info = UpdateInfo(batch_id=batch_id, url=url, size=file_size, md5="")
                    (
                        country_df,
                        theme_df,
                        entity_df,
                        article_df,
                        entity_article_df,
                        parsed_rows,
                    ) = await _stage_aggregate_batch(zip_path, country_lookup)

                    quality_report = _stage_validate_batch(
                        parsed_rows=parsed_rows,
                        country_df=country_df,
                        theme_df=theme_df,
                        entity_df=entity_df,
                    )
                    await asyncio.to_thread(_record_quality, batch_id, quality_report)
                    await asyncio.to_thread(
                        _record_contract,
                        batch_id=batch_id,
                        parsed_rows=parsed_rows,
                        country_rows=int(len(country_df)),
                        theme_rows=int(len(theme_df)),
                        entity_rows=int(len(entity_df)),
                        quality_report=quality_report,
                    )
                    if not quality_report.get("success", False):
                        failed += 1
                        _record_stage_event(batch_id, "backfill", "failed", quality_report.get("statistics", {}))
                        continue

                    summary = await _stage_persist_batch(
                        country_df=country_df,
                        theme_df=theme_df,
                        entity_df=entity_df,
                        article_df=article_df,
                        entity_article_df=entity_article_df,
                        info=hist_info,
                        parsed_rows=parsed_rows,
                    )
                    summary["quality"] = quality_report.get("statistics", {})
                    inserted += 1
                    _record_stage_event(batch_id, "backfill", "success", summary)
                    if broadcast:
                        await broadcast({"type": "batch_ingested", "summary": summary})
            except Exception as exc:
                failed += 1
                _record_stage_event(batch_id, "backfill", "error", {"error": str(exc)})
                logger.exception("Historical backfill batch failed: %s", batch_id)
            finally:
                if not existed and not settings.backfill_keep_zips:
                    try:
                        zip_path.unlink(missing_ok=True)
                    except Exception:
                        pass

        result = {
            "hours": hours,
            "processed": processed,
            "inserted": inserted,
            "skipped": skipped,
            "failed": failed,
            "total": total,
        }
        _set_history_backfill_status(
            running=False,
            ended_at=datetime.now(timezone.utc).isoformat(),
            processed_batches=processed,
            inserted_batches=inserted,
            skipped_batches=skipped,
            failed_batches=failed,
            total_batches=total,
        )
        return result
    except Exception:
        _set_history_backfill_status(
            running=False,
            ended_at=datetime.now(timezone.utc).isoformat(),
            processed_batches=processed,
            inserted_batches=inserted,
            skipped_batches=skipped,
            failed_batches=failed,
            total_batches=total,
        )
        raise


async def start_history_backfill_task(hours: int, *, broadcast=None) -> Tuple[bool, Dict[str, Any]]:
    global _HISTORY_BACKFILL_TASK
    async with _HISTORY_BACKFILL_TASK_LOCK:
        hb = (get_ingest_status().get("history_backfill") or {})
        if hb.get("running"):
            return False, get_ingest_status()
        if _HISTORY_BACKFILL_TASK and not _HISTORY_BACKFILL_TASK.done():
            return False, get_ingest_status()

        async def _runner() -> None:
            try:
                await backfill_history(hours, broadcast=broadcast)
            except Exception:
                logger.exception("History backfill task failed")

        _HISTORY_BACKFILL_TASK = asyncio.create_task(_runner())
        return True, get_ingest_status()

async def ingest_forever(*, broadcast=None, stop_event: asyncio.Event | None = None) -> None:
    """
    Near-real-time loop: poll GDELT and ingest new updates automatically.
    """
    while True:
        if stop_event and stop_event.is_set():
            return
        try:
            await ingest_once(broadcast=broadcast)
        except Exception as e:
            logger.exception("Ingest loop iteration failed")
            if broadcast:
                await broadcast({"type": "ingest_error", "error": str(e)})
        await asyncio.sleep(settings.poll_seconds)
