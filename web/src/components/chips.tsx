import { ESTADO_LABEL, ESTADO_TONE, NIVEL_LABEL } from '../lib/labels'

/** Chip de estado del proyecto (etiqueta siempre: nunca color solo). */
export function StatusChip({ status }: { status: string }) {
  const tone = ESTADO_TONE[status] ?? 'neutral'
  return (
    <span className={`chip ${tone}`}>
      <span
        className="dot"
        style={{ background: `var(--status-${tone === 'neutral' ? 'info' : tone})` }}
        aria-hidden
      />
      {ESTADO_LABEL[status] ?? status}
    </span>
  )
}

const LEVEL_TONE: Record<string, string> = {
  info: 'info',
  good: 'good',
  warn: 'warning',
  critical: 'critical',
}

/** Chip de nivel de alerta. */
export function LevelChip({ level }: { level: string }) {
  const tone = LEVEL_TONE[level] ?? 'neutral'
  return (
    <span className={`chip ${tone}`}>
      <span
        className="dot"
        style={{ background: `var(--status-${tone === 'neutral' ? 'info' : tone})` }}
        aria-hidden
      />
      {(NIVEL_LABEL[level] ?? level).toUpperCase()}
    </span>
  )
}
