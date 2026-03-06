from __future__ import annotations
import json
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Literal, Optional, Tuple
import asyncio
import html as html_lib
import re
from urllib.parse import urlparse

import httpx

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query
import pandas as pd

from .. import db
from ..config import settings
from ..ingest.mappings import load_region_groups, list_continents
from ..ingest.worker import (
    get_ingest_status,
    _source_country_from_url,
    backfill_theme_articles,
    start_ingest_task,
    start_history_backfill_task,
)
from ..ingest.theme_interpretations import theme_interpretation

router = APIRouter(prefix="/api", tags=["api"])

RegionType = Literal["country", "continent", "group"]

def _extract_meta_tag(html_text: str, key: str) -> Optional[str]:
    pattern = re.compile(r'<meta[^>]+(?:property|name)=["\']' + re.escape(key) + r'["\'][^>]*>', re.IGNORECASE)
    m = pattern.search(html_text)
    if not m:
        return None
    tag = m.group(0)
    m2 = re.search(r'content=["\']([^"\']+)["\']', tag, re.IGNORECASE)
    if not m2:
        return None
    return html_lib.unescape(m2.group(1).strip())

def _extract_title(html_text: str) -> Optional[str]:
    m = re.search(r'<title[^>]*>(.*?)</title>', html_text, re.IGNORECASE | re.DOTALL)
    if not m:
        return None
    return html_lib.unescape(m.group(1).strip())

def _fetch_article_meta(url: str) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml",
    }
    try:
        r = httpx.get(
            url,
            headers=headers,
            timeout=settings.article_fetch_timeout,
            follow_redirects=True,
            verify=settings.article_ssl_verify,
        )
        if r.status_code >= 400:
            return None, None, None
        text = r.text[:200000]
        title = _extract_meta_tag(text, "og:title") or _extract_title(text)
        image = _extract_meta_tag(text, "og:image") or _extract_meta_tag(text, "twitter:image")
        desc = (
            _extract_meta_tag(text, "og:description")
            or _extract_meta_tag(text, "twitter:description")
            or _extract_meta_tag(text, "description")
        )
        return title, image, desc
    except Exception:
        return None, None, None

def _prefetch_article_meta(urls: List[str]) -> None:
    for u in urls[: settings.article_meta_fetch_limit]:
        title, image_url, description = _fetch_article_meta(u)
        _upsert_article_meta(u, title, image_url, description)

@db.with_read_lock
def _get_article_meta_map(urls: List[str]) -> Dict[str, dict]:
    if not urls:
        return {}
    con = db.connect()
    try:
        placeholders = ",".join(["?"] * len(urls))
        rows = con.execute(
            f"SELECT url, title, image_url, description FROM article_meta WHERE url IN ({placeholders})",
            urls,
        ).fetchall()
        return {r[0]: {"title": r[1], "image_url": r[2], "description": r[3]} for r in rows}
    finally:
        con.close()

@db.with_lock
def _upsert_article_meta(url: str, title: Optional[str], image_url: Optional[str], description: Optional[str]) -> None:
    con = db.connect()
    try:
        con.execute(
            """
            INSERT INTO article_meta(url, title, image_url, description)
            VALUES (?, ?, ?, ?)
            ON CONFLICT (url) DO UPDATE SET
                title=excluded.title,
                image_url=excluded.image_url,
                description=excluded.description,
                fetched_at=now()
            """,
            [url, title, image_url, description],
        )
    finally:
        con.close()

def _time_window(hours: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(hours=hours)


def _to_utc_hour(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt.replace(minute=0, second=0, microsecond=0)


def _fill_hourly_series(
    rows: List[tuple],
    *,
    tmin: datetime,
    now_utc: Optional[datetime] = None,
) -> List[dict]:
    now = now_utc or datetime.now(timezone.utc)
    start = _to_utc_hour(tmin)
    end = _to_utc_hour(now)

    by_hour: Dict[datetime, tuple[int, Optional[float]]] = {}
    for r in rows:
        ts = r[0]
        if not ts:
            continue
        h = _to_utc_hour(ts)
        by_hour[h] = (int(r[1] or 0), float(r[2]) if r[2] is not None else None)

    out: List[dict] = []
    cur = start
    while cur <= end:
        mentions, avg_tone = by_hour.get(cur, (0, None))
        out.append(
            {
                "hour_ts": cur.isoformat(),
                "mentions": mentions,
                "avg_tone": avg_tone,
            }
        )
        cur += timedelta(hours=1)
    return out


def _window_plan(hours: int) -> Tuple[datetime, datetime, datetime, bool]:
    now = datetime.now(timezone.utc)
    tmin = now - timedelta(hours=hours)
    if hours < settings.use_daily_marts_threshold_hours:
        return tmin, now, now, False

    full_day_start = tmin.replace(hour=0, minute=0, second=0, microsecond=0)
    if tmin != full_day_start:
        full_day_start += timedelta(days=1)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return tmin, full_day_start, today_start, full_day_start < today_start

@db.with_read_lock
def _ingest_counts() -> Dict[str, int]:
    con = db.connect()
    try:
        theme_article = con.execute("SELECT COUNT(*) FROM theme_article").fetchone()[0]
        theme_hour = con.execute("SELECT COUNT(*) FROM theme_hour").fetchone()[0]
        batches = con.execute("SELECT COUNT(*) FROM ingestion_batches").fetchone()[0]
        return {
            "theme_article": int(theme_article or 0),
            "theme_hour": int(theme_hour or 0),
            "ingestion_batches": int(batches or 0),
        }
    finally:
        con.close()


@db.with_read_lock
def _recent_ingest_quality(limit: int = 30) -> List[dict]:
    con = db.connect()
    try:
        rows = con.execute(
            """
            SELECT batch_id, success, evaluated_expectations, unsuccessful_expectations, report_json, created_at
            FROM ingestion_quality
            ORDER BY created_at DESC
            LIMIT ?
            """,
            [limit],
        ).fetchall()
        out = []
        for r in rows:
            report = None
            raw_report = r[4]
            if raw_report:
                try:
                    report = json.loads(raw_report)
                except Exception:
                    report = None
            out.append(
                {
                    "batch_id": r[0],
                    "success": bool(r[1]),
                    "evaluated_expectations": int(r[2] or 0),
                    "unsuccessful_expectations": int(r[3] or 0),
                    "report": report,
                    "created_at": r[5].isoformat() if r[5] else None,
                }
            )
        return out
    finally:
        con.close()


@db.with_read_lock
def _recent_ingest_contracts(limit: int = 30) -> List[dict]:
    con = db.connect()
    try:
        rows = con.execute(
            """
            SELECT batch_id, contract_version, parsed_rows, country_rows, theme_rows, entity_rows,
                   quality_success, quality_report_json, created_at
            FROM ingestion_contract
            ORDER BY created_at DESC
            LIMIT ?
            """,
            [limit],
        ).fetchall()
        out = []
        for r in rows:
            report = None
            if r[7]:
                try:
                    report = json.loads(r[7])
                except Exception:
                    report = None
            out.append(
                {
                    "batch_id": r[0],
                    "contract_version": int(r[1] or 0),
                    "parsed_rows": int(r[2] or 0),
                    "country_rows": int(r[3] or 0),
                    "theme_rows": int(r[4] or 0),
                    "entity_rows": int(r[5] or 0),
                    "quality_success": bool(r[6]),
                    "quality_report": report,
                    "created_at": r[8].isoformat() if r[8] else None,
                }
            )
        return out
    finally:
        con.close()


@db.with_read_lock
def _recent_ingest_stage_events(limit: int = 200, batch_id: Optional[str] = None) -> List[dict]:
    con = db.connect()
    try:
        if batch_id:
            rows = con.execute(
                """
                SELECT event_id, batch_id, stage, status, detail_json, created_at
                FROM ingestion_stage_events
                WHERE batch_id = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                [batch_id, limit],
            ).fetchall()
        else:
            rows = con.execute(
                """
                SELECT event_id, batch_id, stage, status, detail_json, created_at
                FROM ingestion_stage_events
                ORDER BY created_at DESC
                LIMIT ?
                """,
                [limit],
            ).fetchall()
        out = []
        for r in rows:
            detail = None
            if r[4]:
                try:
                    detail = json.loads(r[4])
                except Exception:
                    detail = None
            out.append(
                {
                    "event_id": r[0],
                    "batch_id": r[1],
                    "stage": r[2],
                    "status": r[3],
                    "detail": detail,
                    "created_at": r[5].isoformat() if r[5] else None,
                }
            )
        return out
    finally:
        con.close()

@db.with_lock
def _backfill_source_country(limit: int = 5000) -> None:
    con = db.connect()
    try:
        rows = con.execute(
            "SELECT url FROM theme_article WHERE source_country IS NULL OR source_country = '' LIMIT ?",
            [limit],
        ).fetchall()
        if not rows:
            return
        updates = []
        for (url,) in rows:
            iso2 = _source_country_from_url(url) if url else ""
            updates.append((iso2, url))
        con.executemany("UPDATE theme_article SET source_country = ? WHERE url = ?", updates)
    finally:
        con.close()

@db.with_read_lock
def _list_countries() -> List[dict]:
    con = db.connect()
    try:
        rows = con.execute("""
            SELECT fips2, iso2, iso3, name, continent
            FROM countries
            WHERE iso2 IS NOT NULL
            ORDER BY name
        """).fetchall()
        return [
            {"fips2": r[0], "iso2": r[1], "iso3": r[2], "name": r[3], "continent": r[4]}
            for r in rows
        ]
    finally:
        con.close()

def _resolve_iso2_list(region_type: RegionType, region: str, countries: List[dict]) -> List[str]:
    region = region.strip()
    if region_type == "country":
        return [region.upper()]
    if region_type == "continent":
        iso2s = [c["iso2"] for c in countries if (c.get("continent") or "").lower() == region.lower()]
        return iso2s
    if region_type == "group":
        groups = load_region_groups()
        iso2s = groups.get(region.upper()) or groups.get(region) or []
        return [x.upper() for x in iso2s]
    raise HTTPException(400, "Unknown region_type")

@router.get("/regions")
def regions():
    """
    Lists selectable region dimensions: countries, continents, custom groups.
    """
    countries = _list_countries()
    groups = load_region_groups()
    continents = list_continents()
    return {"countries": countries, "continents": continents, "groups": [{"name": k, "members": v} for k, v in groups.items()]}

@router.get("/health")
def health():
    return {"ok": True}

@router.get("/ingest_status")
def ingest_status():
    status = get_ingest_status()
    counts = _ingest_counts()
    return {
        **status,
        "counts": counts,
    }


@router.get("/ingest_quality")
def ingest_quality(limit: int = Query(default=30, ge=1, le=200)):
    return {"data": _recent_ingest_quality(limit)}


@router.get("/ingest_contracts")
def ingest_contracts(limit: int = Query(default=30, ge=1, le=200)):
    return {"data": _recent_ingest_contracts(limit)}


@router.get("/ingest_stages")
def ingest_stages(limit: int = Query(default=200, ge=1, le=1000), batch_id: str = Query(default="")):
    return {"data": _recent_ingest_stage_events(limit=limit, batch_id=batch_id or None)}

@router.post("/ingest_now")
async def ingest_now():
    started, status = await start_ingest_task()
    return {"started": started, "status": status}


@router.post("/history_backfill")
async def history_backfill(
    hours: int = Query(default=720, ge=1, le=settings.history_backfill_max_hours),
):
    started, status = await start_history_backfill_task(hours)
    return {"started": started, "status": status}

@router.post("/topic_articles_backfill")
async def topic_articles_backfill(
    region_type: RegionType = Query(default="country"),
    region: str = Query(default="US"),
    theme: str = Query(default=""),
    hours: int = Query(default=settings.default_window_hours, ge=1, le=720),
    limit: int = Query(default=200, ge=1, le=2000),
):
    countries = _list_countries()
    iso2s = _resolve_iso2_list(region_type, region, countries)
    if not iso2s or not theme:
        return {"started": False, "inserted": 0}
    asyncio.create_task(backfill_theme_articles(theme, iso2s, hours, limit))
    return {"started": True}

@router.get("/country_summary")
def country_summary(
    hours: int = Query(default=settings.default_window_hours, ge=1, le=720),
    theme: str = Query(default=""),
):
    """
    Avg sentiment per country over the last N hours.
    """
    tmin, full_day_start, today_start, use_daily_marts = _window_plan(hours)
    con = db.connect()
    try:
        if theme and use_daily_marts:
            rows = con.execute(
                """
                WITH all_rows AS (
                    SELECT th.iso2, th.mentions, th.tone_sum
                    FROM theme_hour th
                    WHERE th.hour_ts >= ? AND th.hour_ts < ? AND th.theme = ?
                    UNION ALL
                    SELECT td.iso2, td.mentions, td.tone_sum
                    FROM theme_day td
                    WHERE td.day_ts >= ? AND td.day_ts < ? AND td.theme = ?
                    UNION ALL
                    SELECT th.iso2, th.mentions, th.tone_sum
                    FROM theme_hour th
                    WHERE th.hour_ts >= ? AND th.theme = ?
                )
                SELECT c.iso2, c.iso3, c.name, c.continent,
                       SUM(a.mentions) AS mentions,
                       SUM(a.tone_sum) / NULLIF(SUM(a.mentions), 0) AS avg_tone
                FROM all_rows a
                JOIN countries c ON c.iso2 = a.iso2
                GROUP BY 1,2,3,4
                ORDER BY mentions DESC
                """,
                [tmin, full_day_start, theme, full_day_start.date(), today_start.date(), theme, today_start, theme],
            ).fetchall()
            if not rows and "," in theme:
                base = theme.split(",", 1)[0]
                rows = con.execute(
                    """
                    WITH all_rows AS (
                        SELECT th.iso2, th.mentions, th.tone_sum
                        FROM theme_hour th
                        WHERE th.hour_ts >= ? AND th.hour_ts < ? AND th.theme LIKE ?
                        UNION ALL
                        SELECT td.iso2, td.mentions, td.tone_sum
                        FROM theme_day td
                        WHERE td.day_ts >= ? AND td.day_ts < ? AND td.theme LIKE ?
                        UNION ALL
                        SELECT th.iso2, th.mentions, th.tone_sum
                        FROM theme_hour th
                        WHERE th.hour_ts >= ? AND th.theme LIKE ?
                    )
                    SELECT c.iso2, c.iso3, c.name, c.continent,
                           SUM(a.mentions) AS mentions,
                           SUM(a.tone_sum) / NULLIF(SUM(a.mentions), 0) AS avg_tone
                    FROM all_rows a
                    JOIN countries c ON c.iso2 = a.iso2
                    GROUP BY 1,2,3,4
                    ORDER BY mentions DESC
                    """,
                    [
                        tmin,
                        full_day_start,
                        f"{base},%",
                        full_day_start.date(),
                        today_start.date(),
                        f"{base},%",
                        today_start,
                        f"{base},%",
                    ],
                ).fetchall()
        elif theme:
            rows = con.execute(
                """
                SELECT c.iso2, c.iso3, c.name, c.continent,
                       SUM(th.mentions) AS mentions,
                       SUM(th.tone_sum) / NULLIF(SUM(th.mentions), 0) AS avg_tone
                FROM theme_hour th
                JOIN countries c ON c.iso2 = th.iso2
                WHERE th.hour_ts >= ?
                  AND th.theme = ?
                GROUP BY 1,2,3,4
                ORDER BY mentions DESC
                """,
                [tmin, theme],
            ).fetchall()
            if not rows and "," in theme:
                base = theme.split(",", 1)[0]
                rows = con.execute(
                    """
                    SELECT c.iso2, c.iso3, c.name, c.continent,
                           SUM(th.mentions) AS mentions,
                           SUM(th.tone_sum) / NULLIF(SUM(th.mentions), 0) AS avg_tone
                    FROM theme_hour th
                    JOIN countries c ON c.iso2 = th.iso2
                    WHERE th.hour_ts >= ?
                      AND th.theme LIKE ?
                    GROUP BY 1,2,3,4
                    ORDER BY mentions DESC
                    """,
                    [tmin, f"{base},%"],
                ).fetchall()
        elif use_daily_marts:
            rows = con.execute(
                """
                WITH all_rows AS (
                    SELECT iso2, mentions, tone_sum
                    FROM country_hour
                    WHERE hour_ts >= ? AND hour_ts < ?
                    UNION ALL
                    SELECT iso2, mentions, tone_sum
                    FROM country_day
                    WHERE day_ts >= ? AND day_ts < ?
                    UNION ALL
                    SELECT iso2, mentions, tone_sum
                    FROM country_hour
                    WHERE hour_ts >= ?
                )
                SELECT c.iso2, c.iso3, c.name, c.continent,
                       SUM(a.mentions) AS mentions,
                       SUM(a.tone_sum) / NULLIF(SUM(a.mentions), 0) AS avg_tone
                FROM all_rows a
                JOIN countries c ON c.iso2 = a.iso2
                GROUP BY 1,2,3,4
                ORDER BY mentions DESC
                """,
                [tmin, full_day_start, full_day_start.date(), today_start.date(), today_start],
            ).fetchall()
        else:
            rows = con.execute(
                """
                SELECT c.iso2, c.iso3, c.name, c.continent,
                       SUM(ch.mentions) AS mentions,
                       SUM(ch.tone_sum) / NULLIF(SUM(ch.mentions), 0) AS avg_tone
                FROM country_hour ch
                JOIN countries c ON c.iso2 = ch.iso2
                WHERE ch.hour_ts >= ?
                GROUP BY 1,2,3,4
                ORDER BY mentions DESC
                """,
                [tmin],
            ).fetchall()
        out = []
        for r in rows:
            out.append({
                "iso2": r[0],
                "iso3": r[1],
                "name": r[2],
                "continent": r[3],
                "mentions": int(r[4] or 0),
                "avg_tone": float(r[5]) if r[5] is not None else None,
            })
        return {"hours": hours, "theme": theme or None, "data": out}
    finally:
        con.close()

@router.get("/top_topics")
def top_topics(
    region_type: RegionType = Query(default="country"),
    region: str = Query(default="US"),
    hours: int = Query(default=settings.default_window_hours, ge=1, le=720),
    limit: int = Query(default=50, ge=1, le=200),
):
    """
    Top themes within a region (country/continent/custom group) over the last N hours.
    """
    countries = _list_countries()
    iso2s = _resolve_iso2_list(region_type, region, countries)
    if not iso2s:
        return {"region_type": region_type, "region": region, "hours": hours, "data": []}

    tmin, full_day_start, today_start, use_daily_marts = _window_plan(hours)
    con = db.connect()
    try:
        placeholders = ",".join(["?"] * len(iso2s))
        if use_daily_marts:
            query = f"""
                WITH all_rows AS (
                    SELECT iso2, theme, mentions, tone_sum
                    FROM theme_hour
                    WHERE hour_ts >= ? AND hour_ts < ?
                    UNION ALL
                    SELECT iso2, theme, mentions, tone_sum
                    FROM theme_day
                    WHERE day_ts >= ? AND day_ts < ?
                    UNION ALL
                    SELECT iso2, theme, mentions, tone_sum
                    FROM theme_hour
                    WHERE hour_ts >= ?
                )
                SELECT theme,
                       SUM(mentions) AS mentions,
                       SUM(tone_sum) / NULLIF(SUM(mentions), 0) AS avg_tone
                FROM all_rows
                WHERE iso2 IN ({placeholders})
                GROUP BY 1
                ORDER BY mentions DESC, avg_tone ASC
                LIMIT ?
            """
            params = [tmin, full_day_start, full_day_start.date(), today_start.date(), today_start] + iso2s + [limit]
        else:
            query = f"""
                SELECT theme,
                       SUM(mentions) AS mentions,
                       SUM(tone_sum) / NULLIF(SUM(mentions), 0) AS avg_tone
                FROM theme_hour
                WHERE hour_ts >= ?
                  AND iso2 IN ({placeholders})
                GROUP BY 1
                ORDER BY mentions DESC, avg_tone ASC
                LIMIT ?
            """
            params = [tmin] + iso2s + [limit]
        rows = con.execute(query, params).fetchall()
        out = [
            {
                "theme": r[0],
                "interpretation": theme_interpretation(r[0]),
                "mentions": int(r[1] or 0),
                "avg_tone": float(r[2]) if r[2] is not None else None,
            }
            for r in rows
        ]
        return {"region_type": region_type, "region": region, "hours": hours, "data": out}
    finally:
        con.close()

@router.get("/top_entities")
def top_entities(
    region_type: RegionType = Query(default="country"),
    region: str = Query(default="US"),
    entity_type: Literal["person","org"] = Query(default="person"),
    hours: int = Query(default=settings.default_window_hours, ge=1, le=720),
    limit: int = Query(default=50, ge=1, le=200),
):
    """
    Top people / organizations within a region over the last N hours.
    """
    countries = _list_countries()
    iso2s = _resolve_iso2_list(region_type, region, countries)
    if not iso2s:
        return {"region_type": region_type, "region": region, "hours": hours, "entity_type": entity_type, "data": []}

    tmin, full_day_start, today_start, use_daily_marts = _window_plan(hours)
    con = db.connect()
    try:
        placeholders = ",".join(["?"] * len(iso2s))
        if use_daily_marts:
            query = f"""
                WITH all_rows AS (
                    SELECT iso2, entity_type, entity, mentions, tone_sum
                    FROM entity_hour
                    WHERE hour_ts >= ? AND hour_ts < ?
                    UNION ALL
                    SELECT iso2, entity_type, entity, mentions, tone_sum
                    FROM entity_day
                    WHERE day_ts >= ? AND day_ts < ?
                    UNION ALL
                    SELECT iso2, entity_type, entity, mentions, tone_sum
                    FROM entity_hour
                    WHERE hour_ts >= ?
                )
                SELECT entity,
                       SUM(mentions) AS mentions,
                       SUM(tone_sum) / NULLIF(SUM(mentions), 0) AS avg_tone
                FROM all_rows
                WHERE iso2 IN ({placeholders})
                  AND entity_type = ?
                GROUP BY 1
                ORDER BY mentions DESC
                LIMIT ?
            """
            params = [tmin, full_day_start, full_day_start.date(), today_start.date(), today_start] + iso2s + [entity_type, limit]
        else:
            query = f"""
                SELECT entity,
                       SUM(mentions) AS mentions,
                       SUM(tone_sum) / NULLIF(SUM(mentions), 0) AS avg_tone
                FROM entity_hour
                WHERE hour_ts >= ?
                  AND iso2 IN ({placeholders})
                  AND entity_type = ?
                GROUP BY 1
                ORDER BY mentions DESC
                LIMIT ?
            """
            params = [tmin] + iso2s + [entity_type, limit]
        rows = con.execute(query, params).fetchall()
        out = [{"entity": r[0], "mentions": int(r[1] or 0), "avg_tone": float(r[2]) if r[2] is not None else None} for r in rows]
        return {"region_type": region_type, "region": region, "hours": hours, "entity_type": entity_type, "data": out}
    finally:
        con.close()

@router.get("/timeseries_topic")
def timeseries_topic(
    region_type: RegionType = Query(default="country"),
    region: str = Query(default="US"),
    theme: str = Query(default="ECON_LEGACY"),
    hours: int = Query(default=168, ge=1, le=720),
):
    """
    Hourly time series for a single theme and region.
    """
    countries = _list_countries()
    iso2s = _resolve_iso2_list(region_type, region, countries)
    if not iso2s:
        return {"region_type": region_type, "region": region, "theme": theme, "hours": hours, "data": []}

    now_utc = datetime.now(timezone.utc)
    tmin = now_utc - timedelta(hours=hours)

    con = db.connect()
    try:
        placeholders = ",".join(["?"] * len(iso2s))
        query = f"""
            SELECT hour_ts,
                   SUM(mentions) AS mentions,
                   SUM(tone_sum) / NULLIF(SUM(mentions), 0) AS avg_tone
            FROM theme_hour
            WHERE hour_ts >= ?
              AND iso2 IN ({placeholders})
              AND theme = ?
            GROUP BY 1
            ORDER BY hour_ts ASC
        """
        params = [tmin] + iso2s + [theme]
        rows = con.execute(query, params).fetchall()
        out = _fill_hourly_series(rows, tmin=tmin, now_utc=now_utc)
        return {"region_type": region_type, "region": region, "theme": theme, "hours": hours, "data": out}
    finally:
        con.close()

@router.get("/timeseries_entity")
def timeseries_entity(
    region_type: RegionType = Query(default="country"),
    region: str = Query(default="US"),
    entity_type: Literal["person","org"] = Query(default="person"),
    entity: str = Query(default=""),
    hours: int = Query(default=168, ge=1, le=720),
):
    """
    Hourly time series for a single entity and region.
    """
    if not entity:
        return {"region_type": region_type, "region": region, "entity_type": entity_type, "entity": entity, "hours": hours, "data": []}

    countries = _list_countries()
    iso2s = _resolve_iso2_list(region_type, region, countries)
    if not iso2s:
        return {"region_type": region_type, "region": region, "entity_type": entity_type, "entity": entity, "hours": hours, "data": []}

    now_utc = datetime.now(timezone.utc)
    tmin = now_utc - timedelta(hours=hours)
    con = db.connect()
    try:
        placeholders = ",".join(["?"] * len(iso2s))
        query = f"""
            SELECT hour_ts,
                   SUM(mentions) AS mentions,
                   SUM(tone_sum) / NULLIF(SUM(mentions), 0) AS avg_tone
            FROM entity_hour
            WHERE hour_ts >= ?
              AND iso2 IN ({placeholders})
              AND entity_type = ?
              AND entity = ?
            GROUP BY 1
            ORDER BY hour_ts ASC
        """
        params = [tmin] + iso2s + [entity_type, entity]
        rows = con.execute(query, params).fetchall()
        out = _fill_hourly_series(rows, tmin=tmin, now_utc=now_utc)
        return {"region_type": region_type, "region": region, "entity_type": entity_type, "entity": entity, "hours": hours, "data": out}
    finally:
        con.close()

@router.get("/topic_articles")
def topic_articles(
    background_tasks: BackgroundTasks,
    region_type: RegionType = Query(default="country"),
    region: str = Query(default="US"),
    theme: str = Query(default=""),
    hours: int = Query(default=settings.default_window_hours, ge=1, le=720),
    limit: int = Query(default=20, ge=1, le=100),
    include_meta: bool = Query(default=True),
    prefetch_meta: bool = Query(default=True),
    scope: Literal["about", "from"] = Query(default="about"),
):
    """
    Recent articles (urls) for a theme within a region.
    """
    if not theme:
        return {"region_type": region_type, "region": region, "theme": theme, "hours": hours, "data": []}

    countries = _list_countries()
    iso2s = _resolve_iso2_list(region_type, region, countries)
    if not iso2s:
        return {"region_type": region_type, "region": region, "theme": theme, "hours": hours, "data": []}

    tmin = _time_window(hours)
    region_col = "iso2"

    def _fetch_rows(theme_clause: str, params_tail: List, scan_limit: int) -> List[tuple]:
        con = db.connect()
        try:
            placeholders = ",".join(["?"] * len(iso2s))
            query = f"""
                SELECT url,
                       source,
                       source_country,
                       MAX(hour_ts) AS last_seen,
                       COUNT(*) AS row_count,
                       SUM(mentions) AS mentions,
                       SUM(tone_sum) AS tone_sum
            FROM theme_article
            WHERE hour_ts >= ?
              AND {theme_clause}
            GROUP BY 1,2,3
            ORDER BY last_seen DESC
            LIMIT ?
        """
            params = [tmin] + params_tail + [scan_limit]
            return con.execute(query, params).fetchall()
        finally:
            con.close()

    rows = []
    if scope == "from":
        scan_limit = max(limit * 50, 500)
        rows = _fetch_rows("theme = ?", [theme], scan_limit)
        if not rows and "," in theme:
            base = theme.split(",", 1)[0]
            rows = _fetch_rows("theme LIKE ?", [f"{base},%"], scan_limit)
        filtered = []
        iso2set = set([x.upper() for x in iso2s])
        for r in rows:
            url = r[0]
            source_country = r[2] or _source_country_from_url(url)
            if source_country and source_country.upper() in iso2set:
                filtered.append((r[0], r[1], source_country, r[3], r[4], r[5], r[6]))
            if len(filtered) >= limit:
                break
        rows = filtered
    else:
        region_col = "iso2"
        def _fetch_rows_about(theme_clause: str, params_tail: List, scan_limit: int) -> List[tuple]:
            con = db.connect()
            try:
                placeholders = ",".join(["?"] * len(iso2s))
                query = f"""
                    SELECT url,
                           source,
                           source_country,
                           MAX(hour_ts) AS last_seen,
                           COUNT(*) AS row_count,
                           SUM(mentions) AS mentions,
                           SUM(tone_sum) AS tone_sum
                FROM theme_article
                WHERE hour_ts >= ?
                  AND {region_col} IN ({placeholders})
                  AND {theme_clause}
                GROUP BY 1,2,3
                ORDER BY last_seen DESC
                LIMIT ?
            """
                params = [tmin] + iso2s + params_tail + [scan_limit]
                return con.execute(query, params).fetchall()
            finally:
                con.close()

        rows = _fetch_rows_about("theme = ?", [theme], limit)
        if not rows and "," in theme:
            base = theme.split(",", 1)[0]
            rows = _fetch_rows_about("theme LIKE ?", [f"{base},%"], limit)

    urls = [r[0] for r in rows]
    meta_map = _get_article_meta_map(urls) if include_meta and settings.article_meta_fetch else {}

    if prefetch_meta and settings.article_meta_fetch:
        missing = [u for u in urls if u not in meta_map]
        if missing:
            background_tasks.add_task(_prefetch_article_meta, missing[: settings.article_meta_fetch_limit])

    out = []
    for r in rows:
        url = r[0]
        source = r[1]
        source_country = r[2]
        last_seen = r[3]
        row_count = int(r[4] or 0)
        sum_mentions = r[5]
        sum_tone = r[6]
        mentions = int(sum_mentions or row_count)
        avg_tone = None
        if sum_mentions and sum_mentions > 0 and sum_tone is not None:
            avg_tone = float(sum_tone) / float(sum_mentions)
        meta = meta_map.get(url, {})
        out.append({
            "url": url,
            "source": source or urlparse(url).netloc,
            "source_country": source_country,
            "last_seen": last_seen.isoformat() if last_seen else None,
            "mentions": mentions,
            "avg_tone": avg_tone,
            "title": meta.get("title"),
            "image_url": meta.get("image_url"),
            "description": meta.get("description"),
        })
    return {"region_type": region_type, "region": region, "theme": theme, "hours": hours, "scope": scope, "data": out}

@router.get("/entity_articles")
def entity_articles(
    background_tasks: BackgroundTasks,
    region_type: RegionType = Query(default="country"),
    region: str = Query(default="US"),
    entity_type: Literal["person","org"] = Query(default="person"),
    entity: str = Query(default=""),
    hours: int = Query(default=settings.default_window_hours, ge=1, le=720),
    limit: int = Query(default=20, ge=1, le=100),
    include_meta: bool = Query(default=True),
    prefetch_meta: bool = Query(default=True),
    scope: Literal["about", "from"] = Query(default="about"),
):
    """
    Recent articles (urls) for an entity within a region.
    """
    if not entity:
        return {"region_type": region_type, "region": region, "entity_type": entity_type, "entity": entity, "hours": hours, "data": []}

    countries = _list_countries()
    iso2s = _resolve_iso2_list(region_type, region, countries)
    if not iso2s:
        return {"region_type": region_type, "region": region, "entity_type": entity_type, "entity": entity, "hours": hours, "data": []}

    tmin = _time_window(hours)
    rows: List[tuple] = []

    if scope == "from":
        scan_limit = max(limit * 50, 500)
        con = db.connect()
        try:
            rows = con.execute(
                """
                SELECT url,
                       source,
                       source_country,
                       MAX(hour_ts) AS last_seen,
                       COUNT(*) AS row_count,
                       SUM(mentions) AS mentions,
                       SUM(tone_sum) AS tone_sum
                FROM entity_article
                WHERE hour_ts >= ?
                  AND entity_type = ?
                  AND entity = ?
                GROUP BY 1,2,3
                ORDER BY last_seen DESC
                LIMIT ?
                """,
                [tmin, entity_type, entity, scan_limit],
            ).fetchall()
        finally:
            con.close()

        filtered = []
        iso2set = set([x.upper() for x in iso2s])
        for r in rows:
            url = r[0]
            source_country = r[2] or _source_country_from_url(url)
            if source_country and source_country.upper() in iso2set:
                filtered.append((r[0], r[1], source_country, r[3], r[4], r[5], r[6]))
            if len(filtered) >= limit:
                break
        rows = filtered
    else:
        con = db.connect()
        try:
            placeholders = ",".join(["?"] * len(iso2s))
            query = f"""
                SELECT url,
                       source,
                       source_country,
                       MAX(hour_ts) AS last_seen,
                       COUNT(*) AS row_count,
                       SUM(mentions) AS mentions,
                       SUM(tone_sum) AS tone_sum
                FROM entity_article
                WHERE hour_ts >= ?
                  AND iso2 IN ({placeholders})
                  AND entity_type = ?
                  AND entity = ?
                GROUP BY 1,2,3
                ORDER BY last_seen DESC
                LIMIT ?
            """
            params = [tmin] + iso2s + [entity_type, entity, limit]
            rows = con.execute(query, params).fetchall()
        finally:
            con.close()

    urls = [r[0] for r in rows]
    meta_map = _get_article_meta_map(urls) if include_meta and settings.article_meta_fetch else {}

    if prefetch_meta and settings.article_meta_fetch:
        missing = [u for u in urls if u not in meta_map]
        if missing:
            background_tasks.add_task(_prefetch_article_meta, missing[: settings.article_meta_fetch_limit])

    out = []
    for r in rows:
        url = r[0]
        source = r[1]
        source_country = r[2]
        last_seen = r[3]
        row_count = int(r[4] or 0)
        sum_mentions = r[5]
        sum_tone = r[6]
        mentions = int(sum_mentions or row_count)
        avg_tone = None
        if sum_mentions and sum_mentions > 0 and sum_tone is not None:
            avg_tone = float(sum_tone) / float(sum_mentions)
        meta = meta_map.get(url, {})
        out.append({
            "url": url,
            "source": source or urlparse(url).netloc,
            "source_country": source_country,
            "last_seen": last_seen.isoformat() if last_seen else None,
            "mentions": mentions,
            "avg_tone": avg_tone,
            "title": meta.get("title"),
            "image_url": meta.get("image_url"),
            "description": meta.get("description"),
        })
    return {
        "region_type": region_type,
        "region": region,
        "entity_type": entity_type,
        "entity": entity,
        "hours": hours,
        "scope": scope,
        "data": out,
    }
