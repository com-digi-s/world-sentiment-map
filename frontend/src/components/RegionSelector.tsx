import React from 'react'
import type { RegionType, RegionsPayload } from '../types'

type Props = {
  regions: RegionsPayload
  regionType: RegionType
  setRegionType: (v: RegionType) => void
  region: string
  setRegion: (v: string) => void
}

export default function RegionSelector(props: Props) {
  const { regions, regionType, setRegionType, region, setRegion } = props

  const options = React.useMemo(() => {
    if (regionType === 'country') {
      return regions.countries.map(c => ({ value: c.iso2, label: `${c.name ?? c.iso2} (${c.iso2})` }))
    }
    if (regionType === 'continent') {
      return regions.continents.map(c => ({ value: c, label: c }))
    }
    return regions.groups.map(g => ({ value: g.name, label: `${g.name} (${g.members.length})` }))
  }, [regions, regionType])

  React.useEffect(() => {
    if (!region) {
      if (options.length > 0) setRegion(options[0].value)
      return
    }
    // ensure current region exists for this type
    const exists = options.some(o => o.value === region)
    if (!exists && options.length > 0) setRegion(options[0].value)
  }, [options, region, setRegion])

  return (
    <div style={{ display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap' }}>
      <label style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
        <span style={{ fontSize: 12, opacity: 0.7 }}>Region type</span>
        <select
          value={regionType}
          onChange={(e) => setRegionType(e.target.value as RegionType)}
          style={{ padding: '8px 10px', borderRadius: 10, border: '1px solid #ddd' }}
        >
          <option value="country">Country</option>
          <option value="continent">Continent</option>
          <option value="group">Custom group</option>
        </select>
      </label>

      <label style={{ display: 'flex', flexDirection: 'column', gap: 6, minWidth: 240 }}>
        <span style={{ fontSize: 12, opacity: 0.7 }}>Region</span>
        <select
          value={region}
          onChange={(e) => setRegion(e.target.value)}
          style={{ padding: '8px 10px', borderRadius: 10, border: '1px solid #ddd' }}
        >
          {options.map((o, idx) => (
            <option key={`${o.value}-${idx}`} value={o.value}>{o.label}</option>
          ))}
        </select>
      </label>
    </div>
  )
}
