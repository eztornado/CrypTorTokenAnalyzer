import { pct } from '../lib/format'

/** Delta con color + signo (el signo es el "icono": nunca color solo). */
export function DeltaText({ value }: { value: number | null | undefined }) {
  if (value === null || value === undefined) return <span style={{ color: 'var(--ink-3)' }}>—</span>
  const color = value >= 0 ? 'var(--up)' : 'var(--down)'
  return (
    <span className="num" style={{ color, fontWeight: 600 }}>
      {pct(value)}
    </span>
  )
}
