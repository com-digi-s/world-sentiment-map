import React from 'react'
import type { IngestStageEvent } from '../types'

type Props = {
  events: IngestStageEvent[]
  batchId?: string | null
  isLoading?: boolean
  isError?: boolean
}

type BatchDurationRow = {
  batchId: string
  status: 'success' | 'failed' | 'running' | 'skipped'
  stageMs: Record<string, number | null>
  totalMs: number | null
  latestTs: number
}

function statusColor(status: string): string {
  const s = status.toLowerCase()
  if (s === 'success' || s === 'complete') return '#116d2f'
  if (s === 'skipped' || s === 'already_ingested') return '#666'
  if (s === 'failed' || s === 'error') return '#b00020'
  if (s === 'started') return '#8a6d1f'
  return '#555'
}

function formatWhen(ts?: string | null): string {
  if (!ts) return '-'
  const d = new Date(ts)
  if (Number.isNaN(d.getTime())) return '-'
  return d.toLocaleTimeString()
}

function detailSummary(event: IngestStageEvent): string {
  const detail = event.detail || {}
  if (event.status === 'error' || event.status === 'failed') {
    const err = detail.error
    if (typeof err === 'string' && err.trim()) return err
  }
  if (event.stage === 'aggregate') {
    const parsed = detail.parsed_rows
    if (typeof parsed === 'number') return `parsed_rows=${parsed}`
  }
  if (event.stage === 'validate') {
    const failed = detail.unsuccessful_expectations
    const total = detail.evaluated_expectations
    if (typeof failed === 'number' && typeof total === 'number') return `failed=${failed}/${total}`
  }
  if (event.status === 'already_ingested') return 'already ingested'
  if (event.status === 'skipped') {
    const reason = detail.reason
    if (typeof reason === 'string' && reason) return reason
    return 'skipped'
  }
  return ''
}

function formatDuration(ms: number | null): string {
  if (ms == null || ms < 0) return '-'
  if (ms < 1000) return `${ms}ms`
  const sec = Math.round(ms / 1000)
  if (sec < 60) return `${sec}s`
  const min = Math.floor(sec / 60)
  const rem = sec % 60
  return `${min}m ${rem}s`
}

function stageDurations(events: IngestStageEvent[]): BatchDurationRow[] {
  const byBatch = new Map<string, IngestStageEvent[]>()
  for (const e of events) {
    const b = e.batch_id || ''
    if (!b) continue
    const arr = byBatch.get(b)
    if (arr) arr.push(e)
    else byBatch.set(b, [e])
  }

  const stages = ['discover', 'download', 'aggregate', 'validate', 'persist']
  const out: BatchDurationRow[] = []

  for (const [batchId, rows] of byBatch.entries()) {
    rows.sort((a, b) => {
      const ta = a.created_at ? new Date(a.created_at).getTime() : 0
      const tb = b.created_at ? new Date(b.created_at).getTime() : 0
      return ta - tb
    })
    const starts = new Map<string, number>()
    const stageMs: Record<string, number | null> = {}
    for (const s of stages) stageMs[s] = null

    let latestTs = 0
    let hasFailed = false
    let hasComplete = false
    let hasSkipped = false
    let startTs: number | null = null
    let endTs: number | null = null

    for (const e of rows) {
      const ts = e.created_at ? new Date(e.created_at).getTime() : 0
      if (ts > latestTs) latestTs = ts
      if (startTs == null && ts > 0) startTs = ts
      if (e.stage === 'discover' && e.status === 'started') startTs = ts
      if (e.stage === 'complete' && e.status === 'success') {
        hasComplete = true
        endTs = ts
      }
      if (e.status === 'already_ingested' || (e.stage === 'complete' && e.status === 'skipped')) {
        hasSkipped = true
        if (endTs == null) endTs = ts
      }
      if (e.status === 'failed' || e.status === 'error') {
        hasFailed = true
        if (endTs == null) endTs = ts
      }
      if (e.status === 'started') {
        starts.set(e.stage, ts)
      } else if (e.status === 'success' || e.status === 'failed' || e.status === 'error') {
        const st = starts.get(e.stage)
        if (st != null && stages.includes(e.stage)) {
          stageMs[e.stage] = Math.max(0, ts - st)
        }
      }
    }

    const status: 'success' | 'failed' | 'running' | 'skipped' = hasFailed
      ? 'failed'
      : hasComplete
        ? 'success'
        : hasSkipped
          ? 'skipped'
          : 'running'
    const totalMs = startTs != null && endTs != null ? Math.max(0, endTs - startTs) : null
    out.push({ batchId, status, stageMs, totalMs, latestTs })
  }

  out.sort((a, b) => b.latestTs - a.latestTs)
  return out.slice(0, 5)
}

export default function PipelineTimeline({ events, batchId, isLoading, isError }: Props) {
  const allRows = React.useMemo(() => {
    const copied = [...events]
    copied.sort((a, b) => {
      const ta = a.created_at ? new Date(a.created_at).getTime() : 0
      const tb = b.created_at ? new Date(b.created_at).getTime() : 0
      return ta - tb
    })
    return copied
  }, [events])
  const rows = React.useMemo(
    () => (batchId ? allRows.filter((e) => e.batch_id === batchId) : allRows),
    [allRows, batchId]
  )
  const displayRows = React.useMemo(() => {
    const latestByKey = new Map<string, IngestStageEvent>()
    for (const e of rows) {
      const key = `${e.stage}|${e.status}|${detailSummary(e)}`
      const existing = latestByKey.get(key)
      const et = e.created_at ? new Date(e.created_at).getTime() : 0
      const xt = existing?.created_at ? new Date(existing.created_at).getTime() : 0
      if (!existing || et >= xt) {
        latestByKey.set(key, e)
      }
    }
    return Array.from(latestByKey.values()).sort((a, b) => {
      const ta = a.created_at ? new Date(a.created_at).getTime() : 0
      const tb = b.created_at ? new Date(b.created_at).getTime() : 0
      return ta - tb
    })
  }, [rows])
  const durationRows = React.useMemo(() => stageDurations(allRows), [allRows])

  return (
    <div style={{ border: '1px solid #eee', borderRadius: 12, padding: 10 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', marginBottom: 6 }}>
        <div style={{ fontWeight: 700 }}>Pipeline timeline</div>
        <div style={{ fontSize: 12, opacity: 0.7 }}>
          {batchId ? `batch ${batchId}` : 'recent batches'}
        </div>
      </div>

      {isLoading && <div style={{ fontSize: 12, opacity: 0.7 }}>Loading timeline...</div>}
      {isError && <div style={{ fontSize: 12, color: '#b00020' }}>Could not load pipeline timeline.</div>}

      {!isLoading && !isError && displayRows.length === 0 && (
        <div style={{ fontSize: 12, opacity: 0.7 }}>No stage events yet.</div>
      )}

      {!isLoading && !isError && displayRows.length > 0 && (
        <>
          <div style={{ fontWeight: 700, marginBottom: 6, fontSize: 12 }}>Stage durations (recent batches)</div>
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'minmax(120px, 1fr) 80px repeat(5, 70px) 70px',
              gap: 8,
              fontSize: 12,
              marginBottom: 10,
            }}
          >
            <span style={{ opacity: 0.6 }}>batch</span>
            <span style={{ opacity: 0.6 }}>status</span>
            <span style={{ opacity: 0.6 }}>discover</span>
            <span style={{ opacity: 0.6 }}>download</span>
            <span style={{ opacity: 0.6 }}>aggregate</span>
            <span style={{ opacity: 0.6 }}>validate</span>
            <span style={{ opacity: 0.6 }}>persist</span>
            <span style={{ opacity: 0.6 }}>total</span>
            {durationRows.map((r) => (
              <React.Fragment key={`dur-${r.batchId}`}>
                <code>{r.batchId}</code>
                <span style={{ color: statusColor(r.status), fontWeight: 700 }}>{r.status}</span>
                <span>{formatDuration(r.stageMs.discover ?? null)}</span>
                <span>{formatDuration(r.stageMs.download ?? null)}</span>
                <span>{formatDuration(r.stageMs.aggregate ?? null)}</span>
                <span>{formatDuration(r.stageMs.validate ?? null)}</span>
                <span>{formatDuration(r.stageMs.persist ?? null)}</span>
                <span>{formatDuration(r.totalMs)}</span>
              </React.Fragment>
            ))}
          </div>

          <div style={{ fontWeight: 700, marginBottom: 6, fontSize: 12 }}>Stage events</div>
          <div style={{ display: 'grid', gridTemplateColumns: '90px 110px 120px 1fr', gap: 8, fontSize: 12 }}>
            {displayRows.map((e) => (
              <React.Fragment key={e.event_id}>
                <span style={{ opacity: 0.75 }}>{formatWhen(e.created_at)}</span>
                <code>{e.stage}</code>
                <span style={{ fontWeight: 700, color: statusColor(e.status) }}>{e.status}</span>
                <span style={{ opacity: 0.85 }}>
                  {detailSummary(e) || (e.batch_id && !batchId ? `batch=${e.batch_id}` : '')}
                </span>
              </React.Fragment>
            ))}
          </div>
        </>
      )}
    </div>
  )
}
