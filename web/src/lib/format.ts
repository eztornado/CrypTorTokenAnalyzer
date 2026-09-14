/** Formateadores que replican los de la CLI (src/cta/views/tables.py). */

/** Humaniza USD: $1.23M / $45.6K / $0.000012 / $1,234.56 / — (clona `_short`). */
export function usd(value: number | null | undefined, prefix = '$'): string {
  if (value === null || value === undefined) return '—'
  const magnitude = Math.abs(value)
  for (const [div, suffix] of [
    [1e9, 'B'],
    [1e6, 'M'],
    [1e3, 'K'],
  ] as const) {
    if (magnitude >= div) return `${prefix}${(value / div).toFixed(2)}${suffix}`
  }
  if (magnitude < 1) return `${prefix}${value.toFixed(6).replace(/0+$/, '').replace(/\.$/, '')}`
  return `${prefix}${value.toLocaleString('es-ES', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}

/** +12.5% / -3.0% / — (clona `_pct`, sin color: el color lo pone DeltaText). */
export function pct(value: number | null | undefined): string {
  if (value === null || value === undefined) return '—'
  const sign = value >= 0 ? '+' : ''
  return `${sign}${value.toFixed(1)}%`
}

/** "hace 3h" / "hace 2d" / "hace 5m" / — (clona `_ago` en español). */
export function ago(iso: string | null | undefined): string {
  if (!iso) return '—'
  const then = new Date(iso).getTime()
  if (Number.isNaN(then)) return '—'
  const seconds = (Date.now() - then) / 1000
  if (seconds < 0) return 'ahora'
  if (seconds < 3600) return `hace ${Math.max(0, Math.floor(seconds / 60))}m`
  if (seconds < 86400) return `hace ${Math.floor(seconds / 3600)}h`
  return `hace ${Math.floor(seconds / 86400)}d`
}

export type ScoreTone = 'good' | 'mid' | 'bad'

/** Umbral de la CLI: ≥70 verde, ≥45 amarillo, resto rojo. */
export function scoreTone(value: number | null | undefined): ScoreTone {
  if (value === null || value === undefined) return 'bad'
  if (value >= 70) return 'good'
  if (value >= 45) return 'mid'
  return 'bad'
}

/** Score 0-100 con tono; null → "—". */
export function scoreCell(value: number | null | undefined): string {
  if (value === null || value === undefined) return '—'
  return value.toFixed(0)
}

/** Duración humana para jobs: "1.2s" / "3m 05s". */
export function duration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return '—'
  if (seconds < 60) return `${seconds.toFixed(1)}s`
  const m = Math.floor(seconds / 60)
  const s = Math.round(seconds % 60)
  return `${m}m ${String(s).padStart(2, '0')}s`
}

/** Trunca con elipsis (los títulos de noticias usan 120 en la CLI). */
export function trunc(text: string, max = 120): string {
  return text.length > max ? `${text.slice(0, max)}…` : text
}
