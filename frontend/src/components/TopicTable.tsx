import React from 'react'
import type { TopTopic } from '../types'
import { themeLabel } from '../themeLabels'
import { toneToColor, toneToTextColor } from '../toneColor'

type Props = {
  data: TopTopic[]
  selected?: string
  onSelect?: (theme: string) => void
}

function fmt(n: number | null | undefined) {
  if (n == null) return '-'
  return n.toFixed(2)
}

export default function TopicTable({ data, selected, onSelect }: Props) {
  const [expanded, setExpanded] = React.useState(false)
  const visible = expanded ? data : data.slice(0, 5)
  const canToggle = data.length > 5

  React.useEffect(() => {
    if (data.length <= 5) setExpanded(false)
  }, [data.length])

  return (
    <div style={{ border: '1px solid #eee', borderRadius: 16, padding: 12 }}>
      <div style={{ fontWeight: 700, marginBottom: 8 }}>Top topics</div>
      <div style={{ overflowX: 'auto' }}>
        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
          <thead>
            <tr style={{ textAlign: 'left', borderBottom: '1px solid #eee' }}>
              <th style={{ padding: '8px 6px' }}>Theme code</th>
              <th style={{ padding: '8px 6px' }}>Interpretation</th>
              <th style={{ padding: '8px 6px' }}>Mentions</th>
              <th style={{ padding: '8px 6px' }}>Avg tone</th>
            </tr>
          </thead>
          <tbody>
            {visible.map((t) => (
              <tr
                key={t.theme}
                style={{
                  borderBottom: '1px solid #f2f2f2',
                  background: selected === t.theme ? '#f6f7ff' : 'transparent',
                  cursor: onSelect ? 'pointer' : 'default',
                }}
                onClick={() => (onSelect ? onSelect(t.theme) : undefined)}
              >
                <td style={{ padding: '8px 6px' }}>
                  <code style={{ fontSize: 12 }}>{t.theme}</code>
                </td>
                <td style={{ padding: '8px 6px' }}>
                  {t.interpretation || themeLabel(t.theme)}
                </td>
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
                <td colSpan={4} style={{ padding: 10, opacity: 0.6 }}>No data yet (wait for ingestion).</td>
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
