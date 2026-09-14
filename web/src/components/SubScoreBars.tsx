import type { SubScores } from '../api/types'
import { SUBSCORES } from '../lib/labels'

/**
 * Los 7 sub-scores en el orden fijo de la CLI. Magnitud → un único hue
 * (serie-1); la identidad la lleva la etiqueta, el valor va en tinta.
 */
export function SubScoreBars({ subscores }: { subscores: SubScores | null | undefined }) {
  return (
    <div>
      {SUBSCORES.map(({ key, label }) => {
        const value = subscores?.[key]
        return (
          <div className="subscore-row" key={key}>
            <span className="name">{label}</span>
            <span className="bar" title={value !== null && value !== undefined ? `${label}: ${value}/100` : undefined}>
              {value !== null && value !== undefined && (
                <span className="fill" style={{ width: `${Math.max(0, Math.min(100, value))}%` }} />
              )}
            </span>
            {value !== null && value !== undefined ? (
              <span className="val">{value.toFixed(0)}</span>
            ) : (
              <span className="val na">n/a</span>
            )}
          </div>
        )
      })}
    </div>
  )
}
