import type {
  RegionType,
  RegionsPayload,
  TopTopic,
  TopEntity,
  TonePoint,
  CountrySummary,
  TopicArticle,
  IngestStatus,
  IngestQualityRecord,
  IngestStageEvent,
} from './types'

const API_BASE = import.meta.env.VITE_API_BASE ?? ''
const WS_BASE = import.meta.env.VITE_WS_BASE ?? ''

async function getJSON<T>(path: string): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json() as Promise<T>
}

async function postJSON<T>(path: string): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, { method: 'POST' })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json() as Promise<T>
}

export function fetchRegions(): Promise<RegionsPayload> {
  return getJSON('/api/regions')
}

export function fetchCountrySummary(hours: number, theme?: string): Promise<{hours:number; theme?: string | null; data: CountrySummary[]}> {
  const themeParam = theme ? `&theme=${encodeURIComponent(theme)}` : ''
  return getJSON(`/api/country_summary?hours=${hours}${themeParam}`)
}

export function fetchTopTopics(regionType: RegionType, region: string, hours: number, limit = 50): Promise<{data: TopTopic[]}> {
  return getJSON(`/api/top_topics?region_type=${regionType}&region=${encodeURIComponent(region)}&hours=${hours}&limit=${limit}`)
}

export function fetchTopEntities(regionType: RegionType, region: string, entityType: 'person'|'org', hours: number, limit = 50): Promise<{data: TopEntity[]}> {
  return getJSON(`/api/top_entities?region_type=${regionType}&region=${encodeURIComponent(region)}&entity_type=${entityType}&hours=${hours}&limit=${limit}`)
}

export function fetchTopicSeries(regionType: RegionType, region: string, theme: string, hours: number): Promise<{data: TonePoint[]}> {
  return getJSON(`/api/timeseries_topic?region_type=${regionType}&region=${encodeURIComponent(region)}&theme=${encodeURIComponent(theme)}&hours=${hours}`)
}

export function fetchEntitySeries(regionType: RegionType, region: string, entityType: 'person'|'org', entity: string, hours: number): Promise<{data: TonePoint[]}> {
  return getJSON(`/api/timeseries_entity?region_type=${regionType}&region=${encodeURIComponent(region)}&entity_type=${entityType}&entity=${encodeURIComponent(entity)}&hours=${hours}`)
}

export function fetchTopicArticles(
  regionType: RegionType,
  region: string,
  theme: string,
  hours: number,
  limit = 20,
  scope: 'about'|'from' = 'about',
  includeMeta = true,
  prefetchMeta = true
): Promise<{data: TopicArticle[]}> {
  const im = includeMeta ? 1 : 0
  const pm = prefetchMeta ? 1 : 0
  return getJSON(`/api/topic_articles?region_type=${regionType}&region=${encodeURIComponent(region)}&theme=${encodeURIComponent(theme)}&hours=${hours}&limit=${limit}&include_meta=${im}&prefetch_meta=${pm}&scope=${scope}`)
}

export function fetchEntityArticles(
  regionType: RegionType,
  region: string,
  entityType: 'person'|'org',
  entity: string,
  hours: number,
  limit = 20,
  scope: 'about'|'from' = 'about',
  includeMeta = true,
  prefetchMeta = true
): Promise<{data: TopicArticle[]}> {
  const im = includeMeta ? 1 : 0
  const pm = prefetchMeta ? 1 : 0
  return getJSON(`/api/entity_articles?region_type=${regionType}&region=${encodeURIComponent(region)}&entity_type=${entityType}&entity=${encodeURIComponent(entity)}&hours=${hours}&limit=${limit}&include_meta=${im}&prefetch_meta=${pm}&scope=${scope}`)
}

export function fetchIngestStatus(): Promise<IngestStatus> {
  return getJSON('/api/ingest_status')
}

export function fetchIngestQuality(limit = 10): Promise<{data: IngestQualityRecord[]}> {
  return getJSON(`/api/ingest_quality?limit=${limit}`)
}

export function fetchIngestStages(limit = 200, batchId = ''): Promise<{data: IngestStageEvent[]}> {
  const batchParam = batchId ? `&batch_id=${encodeURIComponent(batchId)}` : ''
  return getJSON(`/api/ingest_stages?limit=${limit}${batchParam}`)
}

export function triggerIngestNow(): Promise<{started: boolean; status: IngestStatus}> {
  return postJSON('/api/ingest_now')
}

export function triggerHistoryBackfill(hours: number): Promise<{started: boolean; status: IngestStatus}> {
  return postJSON(`/api/history_backfill?hours=${hours}`)
}

export function triggerTopicBackfill(regionType: RegionType, region: string, theme: string, hours: number, limit = 200): Promise<{started: boolean}> {
  return postJSON(`/api/topic_articles_backfill?region_type=${regionType}&region=${encodeURIComponent(region)}&theme=${encodeURIComponent(theme)}&hours=${hours}&limit=${limit}`)
}

export function wsURL(): string {
  if (WS_BASE) return `${WS_BASE.replace(/\/+$/, '')}/ws/updates`
  if (API_BASE) {
    const url = new URL(API_BASE, window.location.origin)
    const proto = url.protocol === 'https:' ? 'wss:' : 'ws:'
    return `${proto}//${url.host}/ws/updates`
  }
  const loc = window.location
  const proto = loc.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${proto}//${loc.host}/ws/updates`
}
