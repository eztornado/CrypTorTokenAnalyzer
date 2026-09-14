import { useJobs } from '../api/hooks'
import type { JobRun } from '../api/types'
import { Ago } from '../components/Ago'
import { DataTable, type Column } from '../components/DataTable'
import { StatTile } from '../components/StatTile'
import { EmptyState, ErrorState, LoadingSkeleton } from '../components/states'
import { duration, trunc } from '../lib/format'
import { JOB_LABEL } from '../lib/labels'

function jobName(name: string): string {
  return JOB_LABEL[name] ?? name
}

function statusColor(status: string): string {
  switch (status) {
    case 'ok':
      return 'var(--status-good)'
    case 'partial':
      return 'var(--status-warning)'
    case 'error':
      return 'var(--status-critical)'
    default:
      return 'var(--ink-2)'
  }
}

export function JobsPage() {
  const jobs = useJobs()

  if (jobs.isError) {
    return <ErrorState>{(jobs.error as Error).message}</ErrorState>
  }
  if (jobs.isPending) {
    return <LoadingSkeleton rows={8} />
  }
  const data = jobs.data

  const columns: Column<JobRun>[] = [
    { key: 'job', header: 'Job', render: (r) => <strong>{jobName(r.job_name)}</strong> },
    { key: 'started', header: 'Inicio', align: 'right', render: (r) => <Ago iso={r.started_at} /> },
    { key: 'duration', header: 'Duración', align: 'right', render: (r) => <span className="num">{duration(r.duration_s)}</span> },
    {
      key: 'status',
      header: 'Estado',
      render: (r) => <span style={{ color: statusColor(r.status), fontWeight: 700 }}>{r.status.toUpperCase()}</span>,
    },
    {
      key: 'stats',
      header: 'Detalle',
      render: (r) => (
        <span style={{ color: 'var(--ink-3)' }}>
          {r.stats ? trunc(JSON.stringify(r.stats), 80) : trunc(r.error ?? '', 80)}
        </span>
      ),
    },
  ]

  return (
    <div>
      <div className="page-header">
        <h1>Jobs del scheduler</h1>
        <span className="sub">ejecutados por el daemon — {data?.names.length ?? 0} registrados</span>
      </div>

      <div className="tile-row">
        {data === undefined || Object.keys(data.last).length === 0
          ? null
          : data.names.map((name) => {
              const last = data.last[name]
              return (
                <StatTile
                  key={name}
                  label={jobName(name)}
                  value={
                    last ? (
                      <span style={{ color: statusColor(last.status) }}>{last.status.toUpperCase()}</span>
                    ) : (
                      <span style={{ color: 'var(--ink-3)' }}>sin ejecutar</span>
                    )
                  }
                  meta={last ? <Ago iso={last.started_at} /> : undefined}
                />
              )
            })}
      </div>

      {data && (
        <DataTable
          columns={columns}
          rows={data.runs}
          rowKey={(r) => `${r.job_name}-${r.started_at}`}
          empty={
            <EmptyState>
              El daemon todavía no ha ejecutado ningún job — arranca con <code>cta daemon</code> o revisa{' '}
              <code>docker compose logs -f app</code>.
            </EmptyState>
          }
        />
      )}
    </div>
  )
}
