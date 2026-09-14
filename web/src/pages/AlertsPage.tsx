import { useNavigate, useSearchParams } from 'react-router-dom'

import { useAlerts } from '../api/hooks'
import type { AlertItem } from '../api/types'
import { Ago } from '../components/Ago'
import { DataTable, type Column } from '../components/DataTable'
import { LevelChip } from '../components/chips'
import { EmptyState, ErrorState, LoadingSkeleton } from '../components/states'
import { trunc } from '../lib/format'

const LEVELS = [
  { value: '', label: 'Todos los niveles' },
  { value: 'critical', label: 'Críticas' },
  { value: 'warn', label: 'Avisos' },
  { value: 'good', label: 'Buenas' },
  { value: 'info', label: 'Info' },
]

export function AlertsPage() {
  const [params, setParams] = useSearchParams()
  const navigate = useNavigate()
  const level = params.get('level') ?? ''

  const alerts = useAlerts({ level: level || undefined, limit: 50 })

  const columns: Column<AlertItem>[] = [
    { key: 'when', header: 'Cuándo', align: 'right', render: (a) => <Ago iso={a.created_at} /> },
    { key: 'level', header: 'Nivel', render: (a) => <LevelChip level={a.level} /> },
    {
      key: 'message',
      header: 'Mensaje',
      render: (a) => (
        <>
          {trunc(a.message, 140)}{' '}
          {a.project_slug && (
            <span style={{ color: 'var(--ink-3)' }}>
              · <a href={`/proyecto/${a.project_slug}`}>{a.symbol ?? a.project_slug}</a>
            </span>
          )}
        </>
      ),
    },
  ]

  return (
    <div>
      <div className="page-header">
        <h1>Alertas</h1>
        <span className="sub">{alerts.data ? `${alerts.data.total} en el histórico reciente` : ''}</span>
      </div>

      <div className="filter-row">
        <select
          value={level}
          onChange={(e) => {
            const next = new URLSearchParams(params)
            if (e.target.value) next.set('level', e.target.value)
            else next.delete('level')
            setParams(next, { replace: true })
          }}
          aria-label="Filtrar por nivel"
        >
          {LEVELS.map((l) => (
            <option key={l.value} value={l.value}>
              {l.label}
            </option>
          ))}
        </select>
      </div>

      {alerts.isError && <ErrorState>{(alerts.error as Error).message}</ErrorState>}
      {alerts.isPending && <LoadingSkeleton rows={6} />}
      {alerts.data && (
        <DataTable
          columns={columns}
          rows={alerts.data.items}
          rowKey={(a) => `${a.created_at}-${a.kind}-${a.symbol ?? ''}`}
          onRowClick={(a) => a.project_slug && navigate(`/proyecto/${a.project_slug}`)}
          empty={
            <EmptyState>
              Sin alertas todavía — aparecen cuando el scoring detecta vetos, picos de liquidez o anomalías.
            </EmptyState>
          }
        />
      )}
    </div>
  )
}
