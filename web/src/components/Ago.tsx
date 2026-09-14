import { ago } from '../lib/format'

/** Hace 3h — con title con la fecha completa al pasar el ratón. */
export function Ago({ iso }: { iso: string | null | undefined }) {
  return (
    <span title={iso ? new Date(iso).toLocaleString('es-ES') : undefined} style={{ color: 'var(--ink-3)' }}>
      {ago(iso)}
    </span>
  )
}
