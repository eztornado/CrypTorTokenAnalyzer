/** Etiquetas en español para los vocabularios del dominio. */

export const ESTADO_LABEL: Record<string, string> = {
  DISCOVERED: 'Descubierto',
  WATCHLIST: 'Vigilancia',
  ANALYZED: 'Analizado',
  HIGH_CONVICTION: 'Convicción alta',
  REJECTED: 'Descartado',
  BLOCKED: 'Bloqueado',
}

export type EstadoTone = 'good' | 'warning' | 'critical' | 'neutral'

/** Tonos de estado espejo de top_table (HIGH_CONVICTION verde, BLOCKED rojo…). */
export const ESTADO_TONE: Record<string, EstadoTone> = {
  DISCOVERED: 'neutral',
  WATCHLIST: 'warning',
  ANALYZED: 'neutral',
  HIGH_CONVICTION: 'good',
  REJECTED: 'neutral',
  BLOCKED: 'critical',
}

export const NIVEL_LABEL: Record<string, string> = {
  info: 'info',
  good: 'buena',
  warn: 'aviso',
  critical: 'crítica',
}

/** Orden fijo de la CLI (inspect_ficha): Fundamental, Market, On-chain… */
export const SUBSCORES: { key: keyof import('../api/types').SubScores; label: string }[] = [
  { key: 'fundamental', label: 'Fundamental' },
  { key: 'market', label: 'Mercado' },
  { key: 'onchain', label: 'On-chain' },
  { key: 'narrative', label: 'Narrativa' },
  { key: 'tokenomics', label: 'Tokenomics' },
  { key: 'security', label: 'Seguridad' },
  { key: 'developers', label: 'Desarrollo' },
]

export const JOB_LABEL: Record<string, string> = {
  discovery: 'Descubrimiento',
  market_refresh: 'Mercado',
  resolve_entities: 'Entidades',
  fundamentals: 'Fundamentales',
  enrich_projects: 'Enriquecer',
  github: 'GitHub',
  news: 'Noticias',
  security: 'Seguridad',
  scoring: 'Scoring',
  labels: 'Etiquetas',
}
