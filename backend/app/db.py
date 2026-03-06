from __future__ import annotations
import os
import duckdb
from threading import RLock
from .config import settings

_LOCK = RLock()

def _ensure_parent(path: str) -> None:
    parent = os.path.dirname(path)
    if parent and not os.path.exists(parent):
        os.makedirs(parent, exist_ok=True)

def connect() -> duckdb.DuckDBPyConnection:
    _ensure_parent(settings.db_path)
    con = duckdb.connect(settings.db_path)
    con.execute("PRAGMA threads=4;")
    return con

def init_db() -> None:
    with _LOCK:
        con = connect()
        con.execute("""
        CREATE TABLE IF NOT EXISTS ingestion_batches (
            batch_id VARCHAR PRIMARY KEY,
            file_url VARCHAR,
            md5 VARCHAR,
            size BIGINT,
            ingested_at TIMESTAMP DEFAULT now()
        );
        """)

        con.execute("""
        CREATE TABLE IF NOT EXISTS countries (
            fips2 VARCHAR PRIMARY KEY,
            iso2 VARCHAR,
            iso3 VARCHAR,
            name VARCHAR,
            continent VARCHAR
        );
        """)

        # aggregate sentiment for country (all docs)
        con.execute("""
        CREATE TABLE IF NOT EXISTS country_hour (
            hour_ts TIMESTAMP,
            iso2 VARCHAR,
            mentions BIGINT,
            tone_sum DOUBLE,
            PRIMARY KEY (hour_ts, iso2)
        );
        """)

        # themes per country
        con.execute("""
        CREATE TABLE IF NOT EXISTS theme_hour (
            hour_ts TIMESTAMP,
            iso2 VARCHAR,
            theme VARCHAR,
            mentions BIGINT,
            tone_sum DOUBLE,
            PRIMARY KEY (hour_ts, iso2, theme)
        );
        """)

        # entities per country
        con.execute("""
        CREATE TABLE IF NOT EXISTS entity_hour (
            hour_ts TIMESTAMP,
            iso2 VARCHAR,
            entity_type VARCHAR, -- 'person' or 'org'
            entity VARCHAR,
            mentions BIGINT,
            tone_sum DOUBLE,
            PRIMARY KEY (hour_ts, iso2, entity_type, entity)
        );
        """)

        # daily marts (star-schema style facts for faster long-window queries)
        con.execute("""
        CREATE TABLE IF NOT EXISTS country_day (
            day_ts DATE,
            iso2 VARCHAR,
            mentions BIGINT,
            tone_sum DOUBLE,
            PRIMARY KEY (day_ts, iso2)
        );
        """)

        con.execute("""
        CREATE TABLE IF NOT EXISTS theme_day (
            day_ts DATE,
            iso2 VARCHAR,
            theme VARCHAR,
            mentions BIGINT,
            tone_sum DOUBLE,
            PRIMARY KEY (day_ts, iso2, theme)
        );
        """)

        con.execute("""
        CREATE TABLE IF NOT EXISTS entity_day (
            day_ts DATE,
            iso2 VARCHAR,
            entity_type VARCHAR,
            entity VARCHAR,
            mentions BIGINT,
            tone_sum DOUBLE,
            PRIMARY KEY (day_ts, iso2, entity_type, entity)
        );
        """)

        # article urls per theme (for drill-down)
        con.execute("""
        CREATE TABLE IF NOT EXISTS theme_article (
            hour_ts TIMESTAMP,
            iso2 VARCHAR,
            theme VARCHAR,
            url VARCHAR,
            source VARCHAR,
            source_country VARCHAR,
            tone_sum DOUBLE,
            mentions BIGINT,
            PRIMARY KEY (hour_ts, iso2, theme, url)
        );
        """)
        cols = [r[1] for r in con.execute("PRAGMA table_info('theme_article')").fetchall()]
        if "source_country" not in cols:
            con.execute("ALTER TABLE theme_article ADD COLUMN source_country VARCHAR;")
        if "tone_sum" not in cols:
            con.execute("ALTER TABLE theme_article ADD COLUMN tone_sum DOUBLE;")
        if "mentions" not in cols:
            con.execute("ALTER TABLE theme_article ADD COLUMN mentions BIGINT;")

        # article urls per entity (for drill-down)
        con.execute("""
        CREATE TABLE IF NOT EXISTS entity_article (
            hour_ts TIMESTAMP,
            iso2 VARCHAR,
            entity_type VARCHAR,
            entity VARCHAR,
            url VARCHAR,
            source VARCHAR,
            source_country VARCHAR,
            tone_sum DOUBLE,
            mentions BIGINT,
            PRIMARY KEY (hour_ts, iso2, entity_type, entity, url)
        );
        """)
        cols = [r[1] for r in con.execute("PRAGMA table_info('entity_article')").fetchall()]
        if "source_country" not in cols:
            con.execute("ALTER TABLE entity_article ADD COLUMN source_country VARCHAR;")
        if "tone_sum" not in cols:
            con.execute("ALTER TABLE entity_article ADD COLUMN tone_sum DOUBLE;")
        if "mentions" not in cols:
            con.execute("ALTER TABLE entity_article ADD COLUMN mentions BIGINT;")

        # cached article metadata (title / image)
        con.execute("""
        CREATE TABLE IF NOT EXISTS article_meta (
            url VARCHAR PRIMARY KEY,
            title VARCHAR,
            image_url VARCHAR,
            description VARCHAR,
            fetched_at TIMESTAMP DEFAULT now()
        );
        """)
        cols = [r[1] for r in con.execute("PRAGMA table_info('article_meta')").fetchall()]
        if "description" not in cols:
            con.execute("ALTER TABLE article_meta ADD COLUMN description VARCHAR;")

        con.execute("""
        CREATE TABLE IF NOT EXISTS ingestion_quality (
            batch_id VARCHAR PRIMARY KEY,
            success BOOLEAN,
            evaluated_expectations INTEGER,
            unsuccessful_expectations INTEGER,
            report_json VARCHAR,
            created_at TIMESTAMP DEFAULT now()
        );
        """)

        # Contract between transform/validate stage and persist stage.
        con.execute("""
        CREATE TABLE IF NOT EXISTS ingestion_contract (
            batch_id VARCHAR PRIMARY KEY,
            contract_version INTEGER,
            parsed_rows BIGINT,
            country_rows BIGINT,
            theme_rows BIGINT,
            entity_rows BIGINT,
            quality_success BOOLEAN,
            quality_report_json VARCHAR,
            created_at TIMESTAMP DEFAULT now()
        );
        """)

        # Stage event log for ingest observability and debugging.
        con.execute("""
        CREATE TABLE IF NOT EXISTS ingestion_stage_events (
            event_id VARCHAR PRIMARY KEY,
            batch_id VARCHAR,
            stage VARCHAR,
            status VARCHAR,
            detail_json VARCHAR,
            created_at TIMESTAMP DEFAULT now()
        );
        """)

        con.execute("""
        CREATE INDEX IF NOT EXISTS idx_theme_hour_iso2 ON theme_hour (iso2);
        """)
        con.execute("""
        CREATE INDEX IF NOT EXISTS idx_entity_hour_iso2 ON entity_hour (iso2);
        """)
        con.execute("""
        CREATE INDEX IF NOT EXISTS idx_country_hour_iso2 ON country_hour (iso2);
        """)
        con.execute("""
        CREATE INDEX IF NOT EXISTS idx_country_day_iso2 ON country_day (iso2);
        """)
        con.execute("""
        CREATE INDEX IF NOT EXISTS idx_theme_article_theme ON theme_article (theme);
        """)
        con.execute("""
        CREATE INDEX IF NOT EXISTS idx_theme_day_iso2 ON theme_day (iso2);
        """)
        con.execute("""
        CREATE INDEX IF NOT EXISTS idx_theme_day_theme ON theme_day (theme);
        """)
        con.execute("""
        CREATE INDEX IF NOT EXISTS idx_theme_article_iso2 ON theme_article (iso2);
        """)
        con.execute("""
        CREATE INDEX IF NOT EXISTS idx_theme_article_source_country ON theme_article (source_country);
        """)
        con.execute("""
        CREATE INDEX IF NOT EXISTS idx_entity_article_entity ON entity_article (entity);
        """)
        con.execute("""
        CREATE INDEX IF NOT EXISTS idx_entity_day_iso2 ON entity_day (iso2);
        """)
        con.execute("""
        CREATE INDEX IF NOT EXISTS idx_entity_day_entity ON entity_day (entity);
        """)
        con.execute("""
        CREATE INDEX IF NOT EXISTS idx_entity_article_iso2 ON entity_article (iso2);
        """)
        con.execute("""
        CREATE INDEX IF NOT EXISTS idx_entity_article_source_country ON entity_article (source_country);
        """)
        con.execute("""
        CREATE INDEX IF NOT EXISTS idx_ingestion_stage_batch ON ingestion_stage_events (batch_id);
        """)
        con.execute("""
        CREATE INDEX IF NOT EXISTS idx_ingestion_stage_created ON ingestion_stage_events (created_at);
        """)

        con.close()

def with_write_lock(fn):
    def wrapper(*args, **kwargs):
        with _LOCK:
            return fn(*args, **kwargs)
    return wrapper

def with_read_lock(fn):
    def wrapper(*args, **kwargs):
        return fn(*args, **kwargs)
    return wrapper

# Backward-compatible alias: existing callsites use with_lock for writes.
with_lock = with_write_lock
