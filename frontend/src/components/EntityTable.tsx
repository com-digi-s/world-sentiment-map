import React from 'react'
import type { TopEntity } from '../types'
import { toneToColor, toneToTextColor } from '../toneColor'

type Props = {
  title: string
  data: TopEntity[]
  selected?: string
  onSelect?: (entity: string) => void
}

function fmt(n: number | null | undefined) {
  if (n == null) return '-'
  return n.toFixed(2)
}

export default function EntityTable({ title, data, selected, onSelect }: Props) {
  const [expanded, setExpanded] = React.useState(false)
  const visible = expanded ? data : data.slice(0, 5)
  const canToggle = data.length > 5

  React.useEffect(() => {
    if (data.length <= 5) setExpanded(false)
  }, [data.length])

  return (
    <div style={{ border: '1px solid #eee', borderRadius: 16, padding: 12 }}>
      <div style={{ fontWeight: 700, marginBottom: 8 }}>{title}</div>
      <div style={{ overflowX: 'auto' }}>
        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
          <thead>
            <tr style={{ textAlign: 'left', borderBottom: '1px solid #eee' }}>
              <th style={{ padding: '8px 6px' }}>Entity</th>
              <th style={{ padding: '8px 6px' }}>Mentions</th>
              <th style={{ padding: '8px 6px' }}>Avg tone</th>
            </tr>
          </thead>
          <tbody>
            {visible.map((t) => (
              <tr
                key={t.entity}
                style={{
                  borderBottom: '1px solid #f2f2f2',
                  background: selected === t.entity ? '#f6f7ff' : 'transparent',
                  cursor: onSelect ? 'pointer' : 'default',
                }}
                onClick={() => (onSelect ? onSelect(t.entity) : undefined)}
              >
                <td style={{ padding: '8px 6px' }}>{t.entity}</td>
                <td style={{ padding: '8px 6px' }}>{t.mentions.toLocaleString()}</td>
                <td style={{ padding: '8px 6px' }}>
                  <span style={{
                    padding: '2px 6px',
                    borderRadius: 6,
                    background: toneToColor(t.avg_tone, '#f2f2f2'),
                    color: toneToTextColor(t.avg_tone, '#111'),
                    display: 'inline-block',
                    minWidth: 44,
                    textAlign: 'center',
                  }}>
                    {fmt(t.avg_tone)}
                  </span>
                </td>
              </tr>
            ))}
            {data.length === 0 && (
              <tr>
                <td colSpan={3} style={{ padding: 10, opacity: 0.6 }}>No data yet (wait for ingestion).</td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      {canToggle && (
        <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: 8 }}>
          <button
            onClick={() => setExpanded((v) => !v)}
            style={{
              padding: '6px 10px',
              borderRadius: 10,
              border: '1px solid #eee',
              background: 'white',
              cursor: 'pointer',
              fontWeight: 600,
            }}
          >
            {expanded ? 'Show less' : `Show more (${data.length - 5})`}
          </button>
        </div>
      )}
    </div>
  )
}

