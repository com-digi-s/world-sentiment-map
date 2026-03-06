declare module 'd3-scale-chromatic' {
  export function interpolateRdYlGn(t: number): string
}

declare module 'react-simple-maps' {
  import * as React from 'react'

  export type GeographyFeature = {
    id?: string | number
    rsmKey: string
    [key: string]: unknown
  }

  export type GeographiesChildrenArgs = {
    geographies: GeographyFeature[]
  }

  export type ComposableMapProps = React.SVGProps<SVGSVGElement> & {
    projectionConfig?: Record<string, unknown>
  }

  export const ComposableMap: React.ComponentType<ComposableMapProps>

  export type GeographiesProps = {
    geography: string | Record<string, unknown>
    children?: (args: GeographiesChildrenArgs) => React.ReactNode
  }

  export const Geographies: React.ComponentType<GeographiesProps>

  export type GeographyProps = {
    geography: GeographyFeature
    onClick?: () => void
    style?: Record<string, React.CSSProperties>
  }

  export const Geography: React.ComponentType<GeographyProps>
}
