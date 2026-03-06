import React from 'react'
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid, ReferenceLine } from 'recharts'
import type { TonePoint } from '../types'

type Props = {
  title: string
  points: TonePoint[]
}

function formatHour(s: string | null) {
  if (!s) return ''
  // show MM-DD HH
  try {
    const d = new Date(s)
    const mm = `${d.getUTCMonth() + 1}`.padStart(2, '0')
    const dd = `${d.getUTCDate()}`.padStart(2, '0')
    const hh = `${d.getUTCHours()}`.padStart(2, '0')
    return `${mm}-${dd} ${hh}:00`
  } catch {
    return s
  }
}

export default function TimeSeriesChart({ title, points }: Props) {
  const data = React.useMemo(() => {
    return points.map(p => ({
      hour: formatHour(p.hour_ts),
      hour_raw: p.hour_ts,
      avg_tone: p.avg_tone,
      mentions: p.mentions
    }))
  }, [points])
  const hasTonePoints = React.useMemo(
    () => data.some((d) => d.avg_tone !== null && d.avg_tone !== undefined),
    [data]
  )

  return (
    <div style={{ border: '1px solid #eee', borderRadius: 16, padding: 12 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', marginBottom: 8 }}>
        <div style={{ fontWeight: 700 }}>{title}</div>
        <div style={{ fontSize: 12, opacity: 0.65 }}>UTC time</div>
      </div>
      <div style={{ width: '100%', height: 260 }}>
        <ResponsiveContainer>
          <LineChart data={data}>
            <CartesianGrid strokeDasharray="3 3" />
            <XAxis dataKey="hour" tick={{ fontSize: 11 }} interval="preserveStartEnd" />
            <YAxis tick={{ fontSize: 11 }} />
            <ReferenceLine y={0} stroke="#bbb" strokeDasharray="4 4" />
            <Tooltip
              formatter={(value: unknown, name: string) => {
                if (name === 'avg_tone') {
                  if (value === null || value === undefined) return ['n/a', 'Avg tone']
                  const n = Number(value)
                  return [Number.isNaN(n) ? 'n/a' : n.toFixed(2), 'Avg tone']
                }
                if (name === 'mentions') return [String(value ?? 0), 'Mentions']
                return [String(value ?? ''), name]
              }}
              labelFormatter={(_, payload) => {
                const raw = payload && payload[0] && (payload[0].payload as any)?.hour_raw
                return raw ? String(raw) : ''
              }}
            />
            <Line
              type="linear"
              dataKey="avg_tone"
              stroke="#1f77b4"
              strokeWidth={2}
              dot={{ r: 2, strokeWidth: 0, fill: '#1f77b4' }}
              activeDot={{ r: 4 }}
              connectNulls={false}
              isAnimationActive={false}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
      {!hasTonePoints && (
        <div style={{ marginTop: 8, fontSize: 12, opacity: 0.7 }}>
          No sentiment points in this window yet.
        </div>
      )}
    </div>
  )
}
