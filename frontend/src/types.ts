export type RegionType = 'country' | 'continent' | 'group'

export type Country = {
  fips2: string
  iso2: string
  iso3?: string | null
  name?: string | null
  continent?: string | null
}

export type RegionsPayload = {
  countries: Country[]
  continents: string[]
  groups: { name: string; members: string[] }[]
}

export type TonePoint = { hour_ts: string | null; mentions: number; avg_tone: number | null }

export type TopTopic = { theme: string; interpretation?: string | null; mentions: number; avg_tone: number | null }

export type TopEntity = { entity: string; mentions: number; avg_tone: number | null }

export type TopicArticle = {
  url: string
  source?: string | null
  source_country?: string | null
  last_seen?: string | null
  mentions?: number | null
  avg_tone?: number | null
  title?: string | null
  image_url?: string | null
  description?: string | null
}

export type IngestStatus = {
  running: boolean
  phase?: string | null
  last_start?: string | null
  last_end?: string | null
  last_error?: string | null
  last_batch_id?: string | null
  last_summary?: {
    batch_id?: string | null
    file_url?: string | null
    parsed_rows?: number | null
    countries_rows?: number | null
    themes_rows?: number | null
    entities_rows?: number | null
    ingested_at?: string | null
  } | null
  counts?: {
    theme_article?: number | null
    theme_hour?: number | null
    ingestion_batches?: number | null
  } | null
  history_backfill?: {
    running?: boolean
    hours?: number
    started_at?: string | null
    ended_at?: string | null
    processed_batches?: number
    total_batches?: number
    inserted_batches?: number
    skipped_batches?: number
    failed_batches?: number
    last_batch_id?: string | null
  } | null
}

export type IngestQualityRecord = {
  batch_id: string
  success: boolean
  evaluated_expectations: number
  unsuccessful_expectations: number
  report?: {
    success?: boolean
    statistics?: {
      evaluated_expectations?: number
      unsuccessful_expectations?: number
    }
    results?: Array<Record<string, unknown>>
  } | null
  created_at?: string | null
}

export type IngestStageEvent = {
  event_id: string
  batch_id?: string | null
  stage: string
  status: string
  detail?: Record<string, unknown> | null
  created_at?: string | null
}

export type CountrySummary = {
  iso2: string
  iso3?: string | null
  name?: string | null
  continent?: string | null
  mentions: number
  avg_tone: number | null
}
