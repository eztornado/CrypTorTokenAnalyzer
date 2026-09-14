import { useNavigate, useSearchParams } from 'react-router-dom'

import { sparklinePoints, useMeta, useRanking } from '../api/hooks'
import type { ProjectRow } from '../api/types'
import { Ago } from '../components/Ago'
import { DataTable, type Column } from '../components/DataTable'
import { DeltaText } from '../components/DeltaText'
import { ScoreBadge } from '../components/ScoreBadge'
import { Sparkline } from '../components/Sparkline'
import { StatTile } from '../components/StatTile'
import { StatusChip } from '../components/chips'
import { EmptyState, ErrorState, LoadingSkeleton } from '../components/states'
import { ago, usd } from '../lib/format'
import { ESTADO_LABEL } from '../lib/labels'

const SORTS = [
  { value: 'risk_adjusted', label: 'Score final' },
  { value: 'alpha', label: 'Alpha' },
  { value: 'confidence', label: 'Confianza' },
  { value: 'updated_at', label: 'Actualización' },
]

const ESTADOS = Object.entries(ESTADO_LABEL)

export function RankingPage() {
  const [params, setParams] = useSearchParams()
  const navigate = useNavigate()

  const status = params.get('status') ?? ''
  const chain = params.get('chain') ?? ''
  const q = params.get('q') ?? ''
  const sort = params.get('sort') ?? 'risk_adjusted'
  const order = (params.get('order') as 'asc' | 'desc') ?? 'desc'

  const { data: meta } = useMeta()
  const ranking = useRanking({
    status: status || undefined,
    chain: chain || undefined,
    q: q || undefined,
    sort,
    order,
  })

  const setParam = (key: string, value: string) => {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    setParams(next, { replace: true })
  }

  const onSort = (sortValue: string) => {
    const next = new URLSearchParams(params)
    if (sortValue === sort) {
      next.set('order', order === 'desc' ? 'asc' : 'desc')
    } else {
      next.set('sort', sortValue)
      next.set('order', 'desc')
    }
    setParams(next, { replace: true })
  }

  const highConviction = meta?.counts['HIGH_CONVICTION'] ?? 0
  const blocked = meta?.counts['BLOCKED'] ?? 0

  const columns: Column<ProjectRow>[] = [
    {
      key: 'rank',
      header: '#',
      align: 'right',
      render: (_row, index) => <span className="dim">{ranking.data ? ranking.data.offset + index + 1 : index + 1}</span>,
    },
    {
      key: 'project',
      header: 'Proyecto',
      render: (row) => (
        <>
          <span className="symbol">{row.symbol}</span>{' '}
          <span className="dim">{row.name.length > 20 ? `${row.name.slice(0, 20)}…` : row.name}</span>
        </>
      ),
    },
    { key: 'chain', header: 'Cadena', render: (row) => <span className="dim">{row.chain}</span> },
    { key: 'status', header: 'Estado', render: (row) => <StatusChip status={row.status} /> },
    { key: 'alpha', header: 'Alpha', align: 'right', render: (row) => <ScoreBadge value={row.score?.alpha} /> },
    {
      key: 'final',
      header: 'Final',
      align: 'right',
      sortValue: 'risk_adjusted',
      render: (row) => <ScoreBadge value={row.score?.risk_adjusted} />,
    },
    { key: 'sec', header: 'Seg', align: 'right', render: (row) => <ScoreBadge value={row.score?.subscores.security} bold={false} /> },
    { key: 'fund', header: 'Fund', align: 'right', render: (row) => <ScoreBadge value={row.score?.subscores.fundamental} bold={false} /> },
    { key: 'mkt', header: 'Mkt', align: 'right', render: (row) => <ScoreBadge value={row.score?.subscores.market} bold={false} /> },
    {
      key: 'liq',
      header: 'Liquidez',
      align: 'right',
      render: (row) => <span className="dim num">{usd(row.market?.liquidity_usd)}</span>,
    },
    {
      key: 'conf',
      header: 'Conf',
      align: 'right',
      sortValue: 'confidence',
      render: (row) => <span className="dim num">{row.score?.confidence?.toFixed(0) ?? '—'}</span>,
    },
    {
      key: 'delta24h',
      header: '24h',
      align: 'right',
      render: (row) => <DeltaText value={row.market?.price_change_24h_pct} />,
    },
    {
      key: 'trend',
      header: 'Tendencia',
      align: 'right',
      render: (row) => <Sparkline points={sparklinePoints(row.history)} />,
    },
    { key: 'seen', header: 'Visto', align: 'right', render: (row) => <Ago iso={row.score?.computed_at ?? row.updated_at} /> },
  ]

  return (
    <div>
      <div className="page-header">
        <h1>Ranking</h1>
        <span className="sub">
          por score ajustado por riesgo
          {meta?.last_score_at ? ` · último scoring ${ago(meta.last_score_at)}` : ''}
        </span>
      </div>

      <div className="tile-row">
        <StatTile label="Proyectos" value={meta?.totals.projects ?? '—'} />
        <StatTile label="Convicción alta" value={highConviction} meta={`de ${meta?.totals.projects ?? '—'} seguidos`} />
        <StatTile label="Bloqueados" value={blocked} meta="veto de seguridad" />
        <StatTile label="Snapshots" value={meta ? formatNum(meta.totals.market_snapshots) : '—'} meta="histórico de mercado" />
      </div>

      <div className="filter-row">
        <select value={status} onChange={(e) => setParam('status', e.target.value)} aria-label="Filtrar por estado">
          <option value="">Todos los estados</option>
          {ESTADOS.map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
        <select value={chain} onChange={(e) => setParam('chain', e.target.value)} aria-label="Filtrar por cadena">
          <option value="">Todas las cadenas</option>
          {meta?.chains.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </select>
        <input
          type="search"
          placeholder="Filtrar por símbolo o nombre…"
          value={q}
          onChange={(e) => setParam('q', e.target.value)}
          aria-label="Filtrar ranking"
        />
        <select
          value={sort}
          onChange={(e) => {
            const next = new URLSearchParams(params)
            next.set('sort', e.target.value)
            next.set('order', 'desc')
            setParams(next, { replace: true })
          }}
          aria-label="Ordenar por"
        >
          {SORTS.map((s) => (
            <option key={s.value} value={s.value}>
              Orden: {s.label}
            </option>
          ))}
        </select>
        {ranking.data !== undefined && (
          <span className="dim" style={{ color: 'var(--ink-3)' }}>
            {ranking.data.total} con score
          </span>
        )}
      </div>

      {ranking.isError && <ErrorState>{(ranking.error as Error).message}</ErrorState>}
      {ranking.isPending && <LoadingSkeleton rows={8} />}
      {ranking.data && (
        <DataTable
          columns={columns}
          rows={ranking.data.items}
          rowKey={(row) => row.token_id}
          onRowClick={(row) => navigate(`/proyecto/${row.slug}`)}
          activeSort={sort}
          activeOrder={order}
          onSort={onSort}
          empty={
            <EmptyState>
              Sin scores todavía — ejecuta <code>cta scan</code> para arrancar el pipeline.
            </EmptyState>
          }
        />
      )}

      <p className="footer-note">
        Los scores son herramientas de investigación sin calibración validada — no es consejo financiero. La parte
        operativa sigue en la CLI (<code>cta top</code>, <code>cta inspect</code>).
      </p>
    </div>
  )
}

function formatNum(n: number): string {
  return n.toLocaleString('es-ES')
}
