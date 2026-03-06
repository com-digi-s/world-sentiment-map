import React from 'react'
import type { TopicArticle } from '../types'
import { themeLabel } from '../themeLabels'

type Props = {
  theme?: string
  themeInterpretation?: string
  articles: TopicArticle[]
  aggregateAvgTone?: number | null
  aggregateMentions?: number | null
  onBack?: () => void
  scope?: 'about' | 'from'
  onScopeChange?: (scope: 'about' | 'from') => void
  regionLabel?: string
  onBackfill?: () => void
  backfillBusy?: boolean
  showAbout?: boolean
  showFrom?: boolean
}

function safeHost(url: string) {
  try {
    return new URL(url).hostname
  } catch {
    return ''
  }
}

export default function TopicArticles({
  theme,
  themeInterpretation,
  articles,
  aggregateAvgTone,
  aggregateMentions,
  onBack,
  scope,
  onScopeChange,
  regionLabel,
  onBackfill,
  backfillBusy,
  showAbout = true,
  showFrom = true,
}: Props) {
  if (!theme) return null
  const shownAvgTone = React.useMemo(() => {
    let toneSum = 0
    let mentions = 0
    for (const a of articles) {
      const m = a.mentions ?? 0
      const t = a.avg_tone
      if (t === null || t === undefined || m <= 0) continue
      toneSum += t * m
      mentions += m
    }
    if (mentions <= 0) return null
    return toneSum / mentions
  }, [articles])
  const useAggregateTone = scope !== 'from' && aggregateAvgTone !== null && aggregateAvgTone !== undefined
  const displayTone = useAggregateTone ? aggregateAvgTone : shownAvgTone
  return (
    <div style={{ border: '1px solid #eee', borderRadius: 16, padding: 12 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 8, marginBottom: 8 }}>
        <div style={{ display: 'flex', alignItems: 'baseline', gap: 10, flexWrap: 'wrap' }}>
          <div style={{ fontWeight: 700 }}>
            Articles for {themeInterpretation || themeLabel(theme)}
          </div>
          <div style={{ fontSize: 12, opacity: 0.7 }}>
            Avg sentiment (
            {scope === 'from' ? 'from' : 'about'} {regionLabel || 'region'}
            {useAggregateTone ? ', all mentions' : ', shown articles'}
            ): {displayTone === null || displayTone === undefined ? 'n/a' : displayTone.toFixed(2)}
          </div>
          {useAggregateTone && shownAvgTone !== null && shownAvgTone !== undefined && (
            <div style={{ fontSize: 11, opacity: 0.55 }}>
              Shown article cards sentiment: {shownAvgTone.toFixed(2)}
              {aggregateMentions && aggregateMentions > 0 ? ` | table mentions: ${aggregateMentions}` : ''}
            </div>
          )}
          {scope && onScopeChange && (showAbout || showFrom) && (
            <div style={{ display: 'inline-flex', gap: 6 }}>
              {showAbout && (
                <button
                  onClick={() => onScopeChange('about')}
                  style={{
                    padding: '4px 8px',
                    borderRadius: 10,
                    border: '1px solid #eee',
                    background: scope === 'about' ? '#f6f7ff' : 'white',
                    cursor: 'pointer',
                    fontWeight: 600,
                    fontSize: 12,
                  }}
                >
                  About {regionLabel || 'region'}
                </button>
              )}
              {showFrom && (
                <button
                  onClick={() => onScopeChange('from')}
                  style={{
                    padding: '4px 8px',
                    borderRadius: 10,
                    border: '1px solid #eee',
                    background: scope === 'from' ? '#f6f7ff' : 'white',
                    cursor: 'pointer',
                    fontWeight: 600,
                    fontSize: 12,
                  }}
                >
                  From {regionLabel || 'region'}
                </button>
              )}
            </div>
          )}
        </div>
        {onBack && (
          <button
            onClick={onBack}
            style={{
              padding: '6px 10px',
              borderRadius: 10,
              border: '1px solid #eee',
              background: 'white',
              cursor: 'pointer',
              fontWeight: 600,
            }}
          >
            Back to top topics
          </button>
        )}
      </div>
      {articles.length === 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 6, fontSize: 13, opacity: 0.75 }}>
          <span>No articles yet.</span>
          <span style={{ fontSize: 12, opacity: 0.8 }}>
            Mentions are aggregated from all matching records. Article cards require URL rows; in
            <strong> From {regionLabel || 'region'}</strong> scope, publisher country must also be inferable.
          </span>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            {scope === 'from' && onScopeChange && showAbout && (
              <button
                onClick={() => onScopeChange('about')}
                style={{
                  padding: '4px 8px',
                  borderRadius: 10,
                  border: '1px solid #eee',
                  background: 'white',
                  cursor: 'pointer',
                  fontWeight: 600,
                  fontSize: 12,
                }}
              >
                Switch to About {regionLabel || 'region'}
              </button>
            )}
            {onBackfill && (
              <button
                onClick={onBackfill}
                disabled={backfillBusy}
                style={{
                  padding: '4px 8px',
                  borderRadius: 10,
                  border: '1px solid #eee',
                  background: backfillBusy ? '#f6f6f6' : 'white',
                  cursor: backfillBusy ? 'not-allowed' : 'pointer',
                  fontWeight: 600,
                  fontSize: 12,
                }}
              >
                {backfillBusy ? 'Fetching...' : 'Fetch articles for this topic'}
              </button>
            )}
          </div>
        </div>
      )}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(18rem, 1fr))', gap: '0.75rem' }}>
        {articles.map((a) => {
          const title = a.title || a.url
          const desc = a.description || ''
          const source = a.source || safeHost(a.url)
          return (
            <a
              key={a.url}
              href={a.url}
              target="_blank"
              rel="noreferrer"
              style={{
                textDecoration: 'none',
                color: 'inherit',
                border: '1px solid #eee',
                borderRadius: 12,
                overflow: 'hidden',
                display: 'flex',
                flexDirection: 'column',
                background: 'white',
              }}
            >
              <div style={{ padding: '0.6rem 0.75rem', display: 'flex', flexDirection: 'column', gap: '0.35rem' }}>
                <div style={{ fontSize: 14, fontWeight: 600, lineHeight: 1.2 }}>
                  {title}
                </div>
                {desc && (
                  <div style={{ fontSize: 12, opacity: 0.75, lineHeight: 1.3 }}>
                    {desc}
                  </div>
                )}
                <div style={{ fontSize: 12, opacity: 0.65 }}>
                  {source}
                </div>
                <div style={{ fontSize: 11, opacity: 0.55, wordBreak: 'break-all' }}>
                  {a.url}
                </div>
              </div>
            </a>
          )
        })}
      </div>
    </div>
  )
}
