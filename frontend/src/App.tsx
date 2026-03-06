import React from 'react'
import { useQuery } from '@tanstack/react-query'
import type { RegionType } from './types'
import {
  fetchRegions,
  fetchCountrySummary,
  fetchTopTopics,
  fetchTopEntities,
  fetchTopicSeries,
  fetchEntitySeries,
  fetchTopicArticles,
  fetchEntityArticles,
  fetchIngestStatus,
  fetchIngestQuality,
  fetchIngestStages,
  triggerIngestNow,
  triggerHistoryBackfill,
  triggerTopicBackfill,
} from './api'
import RegionSelector from './components/RegionSelector'
import CountryMap from './components/CountryMap'
import { themeLabel as themeLabelFn } from './themeLabels'
import TopicTable from './components/TopicTable'
import EntityTable from './components/EntityTable'
import TopicArticles from './components/TopicArticles'
import TimeSeriesChart from './components/TimeSeriesChart'
import EntityArticles from './components/EntityArticles'
import PipelineTimeline from './components/PipelineTimeline'
import { useLiveUpdates } from './hooks/useLiveUpdates'

type Tab = 'topics' | 'entities'

export default function App() {
  const [regionType, setRegionType] = React.useState<RegionType>('country')
  const [region, setRegion] = React.useState<string>('US')
  const [hours, setHours] = React.useState<number>(720)
  const [tab, setTab] = React.useState<Tab>('topics')

  const [selectedTheme, setSelectedTheme] = React.useState<string>('')
  const [entityKind, setEntityKind] = React.useState<'person'|'org'>('person')
  const [selectedEntity, setSelectedEntity] = React.useState<string>('')
  const [articleScope, setArticleScope] = React.useState<'about'|'from'>('about')
  const [entityArticleScope, setEntityArticleScope] = React.useState<'about'|'from'>('about')
  const [autoRegionLocked, setAutoRegionLocked] = React.useState<boolean>(false)
  const [hasRegionPref, setHasRegionPref] = React.useState<boolean>(false)
  const [ingestKickBusy, setIngestKickBusy] = React.useState<boolean>(false)
  const [historyBackfillKickBusy, setHistoryBackfillKickBusy] = React.useState<boolean>(false)
  const [topicBackfillBusy, setTopicBackfillBusy] = React.useState<boolean>(false)

  const { liveStatus, lastUpdate } = useLiveUpdates()

  // Regions metadata
  const regionsQ = useQuery({
    queryKey: ['regions'],
    queryFn: fetchRegions,
    staleTime: 1000 * 60 * 60,
  })

  // Global map summary
  const countrySummaryQ = useQuery({
    queryKey: ['country_summary', hours, lastUpdate, selectedTheme],
    queryFn: () => fetchCountrySummary(hours, selectedTheme),
    refetchInterval: liveStatus === 'live' ? 1000 * 60 : false,
  })

  const topTopicsQ = useQuery({
    queryKey: ['top_topics', regionType, region, hours, lastUpdate],
    queryFn: () => fetchTopTopics(regionType, region, hours, 50),
    enabled: !!region,
  })

  const topEntitiesQ = useQuery({
    queryKey: ['top_entities', regionType, region, entityKind, hours, lastUpdate],
    queryFn: () => fetchTopEntities(regionType, region, entityKind, hours, 50),
    enabled: !!region,
  })

  const topicSeriesQ = useQuery({
    queryKey: ['topic_series', regionType, region, selectedTheme, hours, lastUpdate],
    queryFn: () => fetchTopicSeries(regionType, region, selectedTheme, Math.max(hours, 48)),
    enabled: !!selectedTheme,
  })

  const entitySeriesQ = useQuery({
    queryKey: ['entity_series', regionType, region, entityKind, selectedEntity, hours, lastUpdate],
    queryFn: () => fetchEntitySeries(regionType, region, entityKind, selectedEntity, Math.max(hours, 48)),
    enabled: !!selectedEntity,
  })

  const topicArticlesQ = useQuery({
    queryKey: ['topic_articles', regionType, region, selectedTheme, hours, lastUpdate, articleScope],
    queryFn: () => fetchTopicArticles(regionType, region, selectedTheme, hours, 24, articleScope),
    enabled: !!selectedTheme,
    refetchInterval: selectedTheme ? 30000 : false,
  })

  const topicAboutPresenceQ = useQuery({
    queryKey: ['topic_articles_presence', regionType, region, selectedTheme, hours, 'about'],
    queryFn: () => fetchTopicArticles(regionType, region, selectedTheme, hours, 1, 'about', false, false),
    enabled: !!selectedTheme,
    refetchInterval: selectedTheme ? 60000 : false,
  })

  const topicFromPresenceQ = useQuery({
    queryKey: ['topic_articles_presence', regionType, region, selectedTheme, hours, 'from'],
    queryFn: () => fetchTopicArticles(regionType, region, selectedTheme, hours, 1, 'from', false, false),
    enabled: !!selectedTheme,
    refetchInterval: selectedTheme ? 60000 : false,
  })

  const entityArticlesQ = useQuery({
    queryKey: ['entity_articles', regionType, region, entityKind, selectedEntity, hours, lastUpdate, entityArticleScope],
    queryFn: () => fetchEntityArticles(regionType, region, entityKind, selectedEntity, hours, 24, entityArticleScope),
    enabled: !!selectedEntity,
    refetchInterval: selectedEntity ? 30000 : false,
  })

  const entityAboutPresenceQ = useQuery({
    queryKey: ['entity_articles_presence', regionType, region, entityKind, selectedEntity, hours, 'about'],
    queryFn: () => fetchEntityArticles(regionType, region, entityKind, selectedEntity, hours, 1, 'about', false, false),
    enabled: !!selectedEntity,
    refetchInterval: selectedEntity ? 60000 : false,
  })

  const entityFromPresenceQ = useQuery({
    queryKey: ['entity_articles_presence', regionType, region, entityKind, selectedEntity, hours, 'from'],
    queryFn: () => fetchEntityArticles(regionType, region, entityKind, selectedEntity, hours, 1, 'from', false, false),
    enabled: !!selectedEntity,
    refetchInterval: selectedEntity ? 60000 : false,
  })

  const ingestStatusQ = useQuery({
    queryKey: ['ingest_status'],
    queryFn: fetchIngestStatus,
    refetchInterval: (query) => (query.state.data?.running ? 5000 : 30000),
  })

  const ingestQualityQ = useQuery({
    queryKey: ['ingest_quality'],
    queryFn: () => fetchIngestQuality(8),
    refetchInterval: 30000,
  })

  const ingestStagesQ = useQuery({
    queryKey: ['ingest_stages'],
    queryFn: () => fetchIngestStages(300),
    refetchInterval: () => (ingestStatusQ.data?.running ? 5000 : 30000),
  })

  // Map click -> switch to country view
  const handlePickCountry = React.useCallback((iso2: string) => {
    setRegionType('country')
    setRegion(iso2)
    setAutoRegionLocked(true)
  }, [])

  // If regions are loaded and region is empty, default
  React.useEffect(() => {
    if (!regionsQ.data) return
    if (!region) {
      setRegion('US')
    }
  }, [regionsQ.data, region])

  React.useEffect(() => {
    if (!regionsQ.data || autoRegionLocked) return
    try {
      const saved = localStorage.getItem('gdelt_region_pref')
      if (saved) {
        const pref = JSON.parse(saved)
        if (pref?.regionType && pref?.region) {
          setRegionType(pref.regionType)
          setRegion(pref.region)
          setHasRegionPref(true)
          setAutoRegionLocked(true)
          return
        }
      }
    } catch {}
    if (hasRegionPref) return
    const candidates: string[] = []
    try {
      if (typeof document !== 'undefined' && document.documentElement?.lang) {
        candidates.push(document.documentElement.lang)
      }
      if (typeof navigator !== 'undefined') {
        if (navigator.languages?.length) candidates.push(...navigator.languages)
        if (navigator.language) candidates.push(navigator.language)
      }
      if (typeof Intl !== 'undefined' && Intl.DateTimeFormat) {
        const loc = Intl.DateTimeFormat().resolvedOptions().locale
        if (loc) candidates.push(loc)
      }
    } catch {}

    const getRegion = (loc: string) => {
      try {
        if (typeof Intl !== 'undefined' && (Intl as any).Locale) {
          const intlLoc = new (Intl as any).Locale(loc)
          return (intlLoc.region || '').toUpperCase()
        }
      } catch {}
      const m = loc.match(/-([A-Za-z]{2})\b/)
      return m ? m[1].toUpperCase() : ''
    }

    let localeCountry = ''
    for (const c of candidates) {
      const r = getRegion(c)
      if (r) {
        localeCountry = r
        break
      }
    }
    if (!localeCountry) return
    const exists = regionsQ.data.countries.some((c) => c.iso2 === localeCountry)
    if (exists && localeCountry !== region) {
      setRegionType('country')
      setRegion(localeCountry)
      setHasRegionPref(true)
    }
  }, [regionsQ.data, autoRegionLocked, region, hasRegionPref])

  React.useEffect(() => {
    if (!regionsQ.data) return
    try {
      localStorage.setItem('gdelt_region_pref', JSON.stringify({ regionType, region }))
    } catch {}
  }, [regionsQ.data, regionType, region])
  const shellStyle: React.CSSProperties = {
    padding: 16,
    maxWidth: 1200,
    margin: '0 auto',
    display: 'flex',
    flexDirection: 'column',
    gap: 14,
  }

  const ingest = ingestStatusQ.data
  const ingestLast = ingest?.last_end
  const ingestTime = ingestLast ? new Date(ingestLast).toLocaleTimeString() : '-'
  const ingestPhase = ingest?.phase || (ingest?.running ? 'working' : 'idle')
  const articleCount = ingest?.counts?.theme_article ?? 0
  const ingestLine = ingest?.last_error
    ? `Ingest error: ${ingest.last_error}`
    : ingest?.running
      ? `Ingesting: ${ingestPhase}`
      : `Ingest idle | last ${ingestTime}`
  const recentQuality = ingestQualityQ.data?.data ?? []
  const latestQuality = recentQuality.length > 0 ? recentQuality[0] : null
  const stageEvents = ingestStagesQ.data?.data ?? []
  const historyBackfill = ingest?.history_backfill

  const topicHasAbout = (topicAboutPresenceQ.data?.data?.length ?? 0) > 0
  const topicHasFrom = (topicFromPresenceQ.data?.data?.length ?? 0) > 0
  const entityHasAbout = (entityAboutPresenceQ.data?.data?.length ?? 0) > 0
  const entityHasFrom = (entityFromPresenceQ.data?.data?.length ?? 0) > 0

  React.useEffect(() => {
    if (!selectedTheme) return
    if (articleScope === 'about' && !topicHasAbout && topicHasFrom) {
      setArticleScope('from')
    }
    if (articleScope === 'from' && !topicHasFrom && topicHasAbout) {
      setArticleScope('about')
    }
  }, [selectedTheme, articleScope, topicHasAbout, topicHasFrom])

  React.useEffect(() => {
    if (!selectedEntity) return
    if (entityArticleScope === 'about' && !entityHasAbout && entityHasFrom) {
      setEntityArticleScope('from')
    }
    if (entityArticleScope === 'from' && !entityHasFrom && entityHasAbout) {
      setEntityArticleScope('about')
    }
  }, [selectedEntity, entityArticleScope, entityHasAbout, entityHasFrom])

  const handleIngestNow = React.useCallback(async () => {
    if (ingestKickBusy) return
    setIngestKickBusy(true)
    try {
      await triggerIngestNow()
      await ingestStatusQ.refetch()
    } catch {
      // ignore
    } finally {
      setIngestKickBusy(false)
    }
  }, [ingestKickBusy, ingestStatusQ])

  const handleHistoryBackfill = React.useCallback(async () => {
    if (historyBackfillKickBusy || historyBackfill?.running) return
    setHistoryBackfillKickBusy(true)
    try {
      await triggerHistoryBackfill(hours)
      await ingestStatusQ.refetch()
    } catch {
      // ignore
    } finally {
      setHistoryBackfillKickBusy(false)
    }
  }, [historyBackfillKickBusy, historyBackfill?.running, hours, ingestStatusQ])

  const handleTopicBackfill = React.useCallback(async () => {
    if (!selectedTheme || topicBackfillBusy) return
    setTopicBackfillBusy(true)
    try {
      await triggerTopicBackfill(regionType, region, selectedTheme, Math.min(hours, 168), 300)
      await new Promise((r) => setTimeout(r, 800))
      await topicArticlesQ.refetch()
    } catch {
      // ignore
    } finally {
      setTopicBackfillBusy(false)
    }
  }, [selectedTheme, topicBackfillBusy, regionType, region, hours, topicArticlesQ])

  const regionLabel = React.useMemo(() => {
    if (!regionsQ.data) return region
    if (regionType === 'country') {
      const found = regionsQ.data.countries.find((c) => c.iso2 === region)
      return found?.name || region
    }
    return region
  }, [regionsQ.data, regionType, region])
  const selectedThemeInterpretation = React.useMemo(() => {
    if (!selectedTheme) return ''
    const row = topTopicsQ.data?.data?.find((t) => t.theme === selectedTheme)
    return row?.interpretation || themeLabelFn(selectedTheme)
  }, [selectedTheme, topTopicsQ.data])
  const selectedThemeRow = React.useMemo(
    () => topTopicsQ.data?.data?.find((t) => t.theme === selectedTheme) || null,
    [topTopicsQ.data, selectedTheme]
  )
  const selectedEntityRow = React.useMemo(
    () => topEntitiesQ.data?.data?.find((e) => e.entity === selectedEntity) || null,
    [topEntitiesQ.data, selectedEntity]
  )

  return (
    <div style={shellStyle}>
      <header style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
        <div>
          <div style={{ fontSize: 20, fontWeight: 800 }}>GDELT Sentiment Visualizer</div>
          <div style={{ fontSize: 13, opacity: 0.7 }}>
            Real-time sentiment (Tone) over topics, regions, and entities (people/orgs).
          </div>
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: '0.35rem' }}>
          <div style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
            <span style={{
              fontSize: 12,
              padding: '4px 10px',
              borderRadius: 999,
              border: '1px solid #eee',
              background: liveStatus === 'live' ? '#eaffef' : '#fff6f6'
            }}>
              {liveStatus === 'live' ? 'live' : liveStatus === 'connecting' ? 'connecting...' : 'offline'}
            </span>
            <span style={{ fontSize: 12, opacity: 0.6 }}>
              Window: {hours}h
            </span>
          </div>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', fontSize: 12, opacity: 0.7 }}>
            <span>{ingestLine} | Articles indexed: {articleCount}</span>
            <button
              onClick={handleIngestNow}
              disabled={ingestKickBusy}
              style={{
                padding: '4px 8px',
                borderRadius: 10,
                border: '1px solid #eee',
                background: ingestKickBusy ? '#f6f6f6' : 'white',
                cursor: ingestKickBusy ? 'not-allowed' : 'pointer',
                fontWeight: 600,
                fontSize: 12,
              }}
            >
              {ingestKickBusy ? 'Starting...' : 'Ingest now'}
            </button>
            <button
              onClick={handleHistoryBackfill}
              disabled={historyBackfillKickBusy || !!historyBackfill?.running}
              style={{
                padding: '4px 8px',
                borderRadius: 10,
                border: '1px solid #eee',
                background: historyBackfillKickBusy || historyBackfill?.running ? '#f6f6f6' : 'white',
                cursor: historyBackfillKickBusy || historyBackfill?.running ? 'not-allowed' : 'pointer',
                fontWeight: 600,
                fontSize: 12,
              }}
              title="Backfills historical aggregate batches to improve long lookback windows."
            >
              {historyBackfill?.running
                ? `Backfilling ${historyBackfill.processed_batches ?? 0}/${historyBackfill.total_batches ?? 0}`
                : historyBackfillKickBusy
                  ? 'Starting...'
                  : `Backfill ${hours}h`}
            </button>
          </div>
          <div style={{ fontSize: 12, opacity: 0.75, textAlign: 'right' }}>
            {latestQuality
              ? latestQuality.success
                ? `DQ latest: pass (${latestQuality.evaluated_expectations} checks)`
                : `DQ latest: failed (${latestQuality.unsuccessful_expectations}/${latestQuality.evaluated_expectations} failed)`
              : 'DQ latest: n/a'}
          </div>
          {historyBackfill?.running && (
            <div style={{ fontSize: 12, opacity: 0.7, textAlign: 'right' }}>
              Historical backfill in progress. Long lookbacks fill up as batches are processed.
            </div>
          )}
        </div>
      </header>

      {regionsQ.isLoading && <div style={{ opacity: 0.7 }}>Loading regions...</div>}
      {regionsQ.error && <div style={{ color: 'crimson' }}>Could not load regions.</div>}

      {regionsQ.data && (
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', gap: 12, flexWrap: 'wrap' }}>
          <RegionSelector
            regions={regionsQ.data}
            regionType={regionType}
            setRegionType={(v) => { setRegionType(v); setSelectedTheme(''); setSelectedEntity(''); setAutoRegionLocked(true) }}
            region={region}
            setRegion={(v) => { setRegion(v); setSelectedTheme(''); setSelectedEntity(''); setAutoRegionLocked(true) }}
          />
          <label style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            <span style={{ fontSize: 12, opacity: 0.7 }}>Lookback</span>
            <select
              value={hours}
              onChange={(e) => setHours(parseInt(e.target.value, 10))}
              style={{ padding: '8px 10px', borderRadius: 10, border: '1px solid #ddd', minWidth: 220 }}
            >
              <option value={1}>This hour</option>
              <option value={24}>This day (24h)</option>
              <option value={336}>Last 2 weeks</option>
              <option value={720}>Last 1 month</option>
            </select>
          </label>
        </div>
      )}

      <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <div style={{ display: 'flex', gap: 8 }}>
            <button
              onClick={() => setTab('topics')}
              style={{
                padding: '8px 10px',
                borderRadius: 12,
                border: '1px solid #eee',
                background: tab === 'topics' ? '#f6f7ff' : 'white',
                cursor: 'pointer',
                fontWeight: 700,
              }}
            >
              Topics
            </button>
            <button
              onClick={() => setTab('entities')}
              style={{
                padding: '8px 10px',
                borderRadius: 12,
                border: '1px solid #eee',
                background: tab === 'entities' ? '#f6f7ff' : 'white',
                cursor: 'pointer',
                fontWeight: 700,
              }}
            >
              Entities
            </button>
          </div>

          {tab === 'topics' && (
            <>
              <TopicTable
                data={topTopicsQ.data?.data ?? []}
                selected={selectedTheme}
                onSelect={(t) => { setSelectedTheme(t); setSelectedEntity('') }}
              />
              {selectedTheme && (
                <TopicArticles
                  theme={selectedTheme}
                  themeInterpretation={selectedThemeInterpretation}
                  articles={topicArticlesQ.data?.data ?? []}
                  aggregateAvgTone={selectedThemeRow?.avg_tone ?? null}
                  aggregateMentions={selectedThemeRow?.mentions ?? null}
                  onBack={() => setSelectedTheme('')}
                  scope={articleScope}
                  onScopeChange={setArticleScope}
                  regionLabel={regionLabel}
                  onBackfill={handleTopicBackfill}
                  backfillBusy={topicBackfillBusy}
                  showAbout={topicHasAbout}
                  showFrom={topicHasFrom}
                />
              )}
            </>
          )}

          {tab === 'entities' && (
            <>
              <div style={{ display: 'flex', gap: 8 }}>
                <button
                  onClick={() => { setEntityKind('person'); setSelectedEntity('') }}
                  style={{
                    padding: '8px 10px',
                    borderRadius: 12,
                    border: '1px solid #eee',
                    background: entityKind === 'person' ? '#f6f7ff' : 'white',
                    cursor: 'pointer',
                    fontWeight: 700,
                  }}
                >
                  People
                </button>
                <button
                  onClick={() => { setEntityKind('org'); setSelectedEntity('') }}
                  style={{
                    padding: '8px 10px',
                    borderRadius: 12,
                    border: '1px solid #eee',
                    background: entityKind === 'org' ? '#f6f7ff' : 'white',
                    cursor: 'pointer',
                    fontWeight: 700,
                  }}
                >
                  Orgs
                </button>
              </div>
              <EntityTable
                title={entityKind === 'person' ? 'Top people' : 'Top organizations'}
                data={topEntitiesQ.data?.data ?? []}
                selected={selectedEntity}
                onSelect={(e) => { setSelectedEntity(e); setSelectedTheme('') }}
              />
              {selectedEntity && (
                <EntityArticles
                  entity={selectedEntity}
                  entityKind={entityKind}
                  articles={entityArticlesQ.data?.data ?? []}
                  aggregateAvgTone={selectedEntityRow?.avg_tone ?? null}
                  aggregateMentions={selectedEntityRow?.mentions ?? null}
                  scope={entityArticleScope}
                  onScopeChange={setEntityArticleScope}
                  regionLabel={regionLabel}
                  showAbout={entityHasAbout}
                  showFrom={entityHasFrom}
                />
              )}
            </>
          )}
        </div>

        <div style={{ width: '100vw', marginLeft: 'calc(50% - 50vw)', marginRight: 'calc(50% - 50vw)' }}>
          <CountryMap
            data={countrySummaryQ.data?.data ?? []}
            onPick={handlePickCountry}
            themeLabel={selectedTheme ? selectedThemeInterpretation : undefined}
          />
        </div>

        {recentQuality.length > 0 && (
          <div style={{ border: '1px solid #eee', borderRadius: 12, padding: 10 }}>
            <div style={{ fontWeight: 700, marginBottom: 6 }}>Ingest quality (recent)</div>
            <div style={{ display: 'grid', gridTemplateColumns: 'minmax(160px, 1fr) 110px 1fr', gap: 8, fontSize: 12 }}>
              {recentQuality.slice(0, 5).map((q) => (
                <React.Fragment key={q.batch_id}>
                  <code>{q.batch_id}</code>
                  <span style={{ color: q.success ? '#116d2f' : '#b00020', fontWeight: 700 }}>
                    {q.success ? 'pass' : 'fail'}
                  </span>
                  <span>
                    {q.unsuccessful_expectations}/{q.evaluated_expectations} failed
                  </span>
                </React.Fragment>
              ))}
            </div>
          </div>
        )}

        <PipelineTimeline
          events={stageEvents}
          batchId={ingest?.last_batch_id}
          isLoading={ingestStagesQ.isLoading}
          isError={!!ingestStagesQ.error}
        />
      </div>
      {(selectedTheme || selectedEntity) && (
        <TimeSeriesChart
          title={
            selectedTheme
              ? `Sentiment over time - ${selectedThemeInterpretation}`
              : `Sentiment over time - ${selectedEntity}`
          }
          points={
            selectedTheme
              ? (topicSeriesQ.data?.data ?? [])
              : (entitySeriesQ.data?.data ?? [])
          }
        />
      )}
      <footer style={{ fontSize: 12, opacity: 0.65, paddingBottom: 8 }}>
        Ingestion polls GDELT translation GKG updates and aggregates hourly. Sentiment uses V2Tone first value.
      </footer>
    </div>
  )
}




