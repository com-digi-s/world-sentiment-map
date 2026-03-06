import { scaleLinear } from 'd3-scale'
import { interpolateRdYlGn } from 'd3-scale-chromatic'

const SCALE = scaleLinear<string>()
  .domain([-10, 0, 10])
  .range([interpolateRdYlGn(0), interpolateRdYlGn(0.5), interpolateRdYlGn(1)])

export function toneToColor(tone?: number | null, missing = '#eee') {
  if (tone == null || Number.isNaN(tone)) return missing
  const t = Math.max(-10, Math.min(10, tone))
  return SCALE(t)
}

export function toneToTextColor(_tone?: number | null, missing = '#111') {
  return missing
}
