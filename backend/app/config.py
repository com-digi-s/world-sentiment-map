from __future__ import annotations
from pydantic import BaseModel
import os

def _env_bool(name: str, default: bool) -> bool:
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() not in {"0", "false", "no", "off"}

class Settings(BaseModel):
    # Data / ingest
    db_path: str = os.getenv("DB_PATH", "data/gdelt_sentiment.duckdb")
    cache_dir: str = os.getenv("CACHE_DIR", "data/cache")
    poll_seconds: int = int(os.getenv("POLL_SECONDS", "60"))  # check for new GDELT update every N seconds
    max_themes_per_doc: int = int(os.getenv("MAX_THEMES_PER_DOC", "50"))
    max_entities_per_doc: int = int(os.getenv("MAX_ENTITIES_PER_DOC", "20"))
    max_article_urls_per_batch: int = int(os.getenv("MAX_ARTICLE_URLS_PER_BATCH", "2000"))
    max_article_urls_per_theme: int = int(os.getenv("MAX_ARTICLE_URLS_PER_THEME", "5"))
    max_article_urls_per_entity: int = int(os.getenv("MAX_ARTICLE_URLS_PER_ENTITY", "5"))
    gdelt_batch_minutes: int = int(os.getenv("GDELT_BATCH_MINUTES", "15"))
    backfill_max_hours: int = int(os.getenv("BACKFILL_MAX_HOURS", "168"))
    history_backfill_max_hours: int = int(os.getenv("HISTORY_BACKFILL_MAX_HOURS", "720"))
    backfill_keep_zips: bool = _env_bool("BACKFILL_KEEP_ZIPS", False)
    use_daily_marts_threshold_hours: int = int(os.getenv("USE_DAILY_MARTS_THRESHOLD_HOURS", "72"))
    dq_min_parsed_rows: int = int(os.getenv("DQ_MIN_PARSED_ROWS", "100"))
    dq_max_parsed_rows: int = int(os.getenv("DQ_MAX_PARSED_ROWS", "500000"))
    # GDELT fetch
    gdelt_ssl_verify: bool = _env_bool("GDELT_SSL_VERIFY", True)
    gdelt_ca_bundle: str = os.getenv("GDELT_CA_BUNDLE", "")
    gdelt_allow_insecure_fallback: bool = _env_bool("GDELT_ALLOW_INSECURE_FALLBACK", True)
    # Article metadata fetch
    article_meta_fetch: bool = _env_bool("ARTICLE_META_FETCH", True)
    article_ssl_verify: bool = _env_bool("ARTICLE_SSL_VERIFY", True)
    article_fetch_timeout: float = float(os.getenv("ARTICLE_FETCH_TIMEOUT", "8"))
    article_meta_fetch_limit: int = int(os.getenv("ARTICLE_META_FETCH_LIMIT", "10"))
    # API
    cors_origins: str = os.getenv("CORS_ORIGINS", "*")
    # UI
    default_window_hours: int = int(os.getenv("DEFAULT_WINDOW_HOURS", "720"))

settings = Settings()
