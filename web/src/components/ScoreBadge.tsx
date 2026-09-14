import { scoreCell, scoreTone } from '../lib/format'

const TONE_COLOR: Record<string, string> = {
  good: 'var(--status-good)',
  mid: 'var(--status-warning)',
  bad: 'var(--status-critical)',
}

/** Score numérico con el umbral de la CLI (≥70 verde, ≥45 amarillo, resto rojo). */
export function ScoreBadge({ value, bold = true }: { value: number | null | undefined; bold?: boolean }) {
  if (value === null || value === undefined) {
    return <span style={{ color: 'var(--ink-3)' }}>—</span>
  }
  return (
    <span className="num" style={{ color: TONE_COLOR[scoreTone(value)], fontWeight: bold ? 700 : 500 }}>
      {scoreCell(value)}
    </span>
  )
}
