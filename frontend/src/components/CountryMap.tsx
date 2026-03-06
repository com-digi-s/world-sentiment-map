import React from 'react'
import { ComposableMap, Geographies, Geography } from 'react-simple-maps'
import type { CountrySummary } from '../types'
import { toneToColor } from '../toneColor'

type Props = {
  data: CountrySummary[]
  onPick?: (iso2: string) => void
  themeLabel?: string
}

// This geojson has "id" as ISO3 (e.g. "DEU")
const GEO_URL = '/world.geojson'

export default function CountryMap({ data, onPick, themeLabel }: Props) {
  const toneByIso3 = React.useMemo(() => {
    const m = new Map<string, number>()
    for (const c of data) {
      if (c.iso3 && c.avg_tone != null) m.set(c.iso3, c.avg_tone)
    }
    return m
  }, [data])

  const iso2ByIso3 = React.useMemo(() => {
    const m = new Map<string, string>()
    for (const c of data) {
      if (c.iso3) m.set(c.iso3, c.iso2)
    }
    return m
  }, [data])

  const color = React.useCallback((tone: number | undefined) => {
    return toneToColor(tone, '#eee')
  }, [])

  return (
    <div style={{ border: '0.0625rem solid #eee', borderRadius: '1rem', padding: '0.75rem' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', marginBottom: '0.5rem' }}>
        <div style={{ fontWeight: 700 }}>
          World sentiment map{themeLabel ? ` - ${themeLabel}` : ''}
        </div>
        <div style={{ fontSize: '0.75rem', opacity: 0.65 }}>Tone clamped to [-10, 10]</div>
      </div>

      <ComposableMap projectionConfig={{ scale: 180 }} style={{ width: '100%', height: '65vh' }}>
        <Geographies geography={GEO_URL}>
          {({ geographies }) =>
            geographies.map((geo) => {
              const iso3 = geo.id as string
              const tone = toneByIso3.get(iso3)
              const iso2 = iso2ByIso3.get(iso3)
              return (
                <Geography
                  key={geo.rsmKey}
                  geography={geo}
                  onClick={() => (iso2 && onPick ? onPick(iso2) : undefined)}
                  style={{
                    default: { fill: color(tone), outline: 'none' },
                    hover: { fill: '#999', outline: 'none' },
                    pressed: { fill: '#666', outline: 'none' },
                  }}
                />
              )
            })
          }
        </Geographies>
      </ComposableMap>

      <div style={{ fontSize: '0.75rem', opacity: 0.7 }}>
        Click a country to switch the region selector (if available).
      </div>
    </div>
  )
}

