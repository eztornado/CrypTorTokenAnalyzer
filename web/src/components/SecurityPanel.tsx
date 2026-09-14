import type { SecurityAssessment } from '../api/types'
import { Ago } from './Ago'

const SEV_ORDER: Record<string, string> = { critical: 'critical', high: 'high', medium: 'medium' }

/** Informe de seguridad espejo de `cta security`: score, veto y hallazgos. */
export function SecurityPanel({ assessment, symbol }: { assessment: SecurityAssessment | null; symbol: string }) {
  return (
    <div className="panel">
      <h3>🔒 Seguridad — {symbol}</h3>
      {!assessment && <div className="state">Sin evaluación de seguridad todavía.</div>}
      {assessment && (
        <>
          <div style={{ marginBottom: 8 }}>
            <span style={{ fontWeight: 700, color: assessment.veto ? 'var(--status-critical)' : 'var(--status-good)' }}>
              Score: {assessment.score.toFixed(0)}/100
            </span>{' '}
            <span className="dim" style={{ color: 'var(--ink-3)' }}>
              · <Ago iso={assessment.assessed_at} /> · {assessment.source}
            </span>
          </div>
          {assessment.veto && <div className="veto-banner">⛔ HARD VETO — proyecto bloqueado</div>}
          {assessment.findings.length === 0 ? (
            <div style={{ color: 'var(--status-good)' }}>Sin señales de riesgo detectadas.</div>
          ) : (
            assessment.findings.map((f, i) => (
              <div className="finding" key={i}>
                <span className={`sev ${SEV_ORDER[f.severity ?? ''] ?? ''}`}>[{(f.severity ?? '?').toUpperCase()}]</span>
                <span>{f.message}</span>
              </div>
            ))
          )}
        </>
      )}
    </div>
  )
}
