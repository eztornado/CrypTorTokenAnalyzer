import type { ReactNode } from 'react'

/** Tile de cabecera: etiqueta + valor (+ meta opcional). */
export function StatTile({ label, value, meta }: { label: string; value: ReactNode; meta?: ReactNode }) {
  return (
    <div className="tile">
      <div className="label">{label}</div>
      <div className="value">{value}</div>
      {meta !== undefined && <div className="meta">{meta}</div>}
    </div>
  )
}
