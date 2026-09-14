import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'

import {
  useProject,
  useProjectAlerts,
  useProjectNews,
  useProjectSnapshots,
  useTokenMarket,
  useTokenPredictions,
  useTokenScores,
  useTokenSecurity,
} from '../api/hooks'
import type { TokenWithScore } from '../api/types'
import { Ago } from '../components/Ago'
import { DeltaText } from '../components/DeltaText'
import { ScoreBadge } from '../components/ScoreBadge'
import { SecurityPanel } from '../components/SecurityPanel'
import { StatTile } from '../components/StatTile'
import { StatusChip } from '../components/chips'
import { SubScoreBars } from '../components/SubScoreBars'
import { TrendChart, type TrendSeries } from '../components/TrendChart'
import { ErrorState, LoadingSkeleton } from '../components/states'
import { ago, pct, usd } from '../lib/format'

const TABS = ['Score', 'Precio', 'Liquidez', 'Fundamentales'] as const
type Tab = (typeof TABS)[number]

/** Pestaña de crecimiento del score actual (clona el bloque GROWTH de la CLI). */
const GROWTH_KEYS: { key: string; label: string; unit: 'pct' | 'count' }[] = [
  { key: 'liquidity_7d_pct', label: 'Liquidez 7d', unit: 'pct' },
  { key: 'tvl_7d_pct', label: 'TVL 7d', unit: 'pct' },
  { key: 'tvl_30d_pct', label: 'TVL 30d', unit: 'pct' },
  { key: 'volume_7d_pct', label: 'Vol 7d', unit: 'pct' },
  { key: 'price_7d_pct', label: 'Precio 7d', unit: 'pct' },
  { key: 'news_count_7d', label: 'Noticias 7d', unit: 'count' },
  { key: 'github_commits_30d', label: 'Commits 30d', unit: 'count' },
]

export function ProjectDetailPage() {
  const { slug = '' } = useParams()
  const [tab, setTab] = useState<Tab>('Score')

  const project = useProject(slug)
  const news = useProjectNews(slug)
  const alerts = useProjectAlerts(slug)
  const snapshots = useProjectSnapshots(slug)

  // Token "primario": el puntuado más reciente; si no hay scores, el primero.
  const tokens: TokenWithScore[] = project.data?.tokens ?? []
  const primary = tokens.find((t) => t.score !== null) ?? tokens[0]
  const tokenId = primary?.id

  const scores = useTokenScores(tokenId)
  const markets = useTokenMarket(tokenId)
  const security = useTokenSecurity(tokenId)
  const predictions = useTokenPredictions(tokenId)

  if (project.isError) {
    return <ErrorState>{(project.error as Error).message}</ErrorState>
  }
  if (project.isPending) {
    return <LoadingSkeleton rows={10} />
  }
  const p = project.data

  const market = p.market
  const score = primary?.score ?? null

  const seriesByTab: Record<Tab, TrendSeries[]> = {
    Score:
      scores.data && scores.data.length > 0
        ? [
            {
              key: 'alpha',
              label: 'Alpha',
              color: 'series-1',
              points: scores.data.filter((s) => s.alpha !== null).map((s) => ({ t: s.computed_at, value: s.alpha as number })),
            },
            {
              key: 'final',
              label: 'Final',
              color: 'series-2',
              points: scores.data
                .filter((s) => s.risk_adjusted !== null)
                .map((s) => ({ t: s.computed_at, value: s.risk_adjusted as number })),
            },
          ]
        : [],
    Precio:
      markets.data && markets.data.length > 0
        ? [
            {
              key: 'price',
              label: 'Precio (USD)',
              color: 'series-1',
              points: markets.data.filter((m) => m.price_usd !== null).map((m) => ({ t: m.t, value: m.price_usd as number })),
            },
          ]
        : [],
    Liquidez:
      markets.data && markets.data.length > 0
        ? [
            {
              key: 'liq',
              label: 'Liquidez (USD)',
              color: 'series-1',
              points: markets.data
                .filter((m) => m.liquidity_usd !== null)
                .map((m) => ({ t: m.t, value: m.liquidity_usd as number })),
            },
          ]
        : [],
    Fundamentales:
      snapshots.data && snapshots.data.fundamental.length > 0
        ? [
            {
              key: 'tvl',
              label: 'TVL (USD)',
              color: 'series-1',
              points: snapshots.data.fundamental
                .filter((f) => f.tvl_usd !== null)
                .map((f) => ({ t: f.t, value: f.tvl_usd as number })),
            },
          ]
        : [],
  }

  const prediction = predictions.data?.[0]

  return (
    <div>
      <div className="page-header">
        <h1>
          {primary?.symbol ?? p.name} <span style={{ color: 'var(--ink-3)' }}>· {p.name}</span>
        </h1>
        <StatusChip status={p.status} />
      </div>

      <div style={{ color: 'var(--ink-3)', marginBottom: 12, fontSize: 12.5 }}>
        {primary && (
          <>
            {primary.chain} · <code>{primary.address}</code>
          </>
        )}{' '}
        {p.first_source && <>· fuente: {p.first_source}</>} · visto <Ago iso={p.first_seen_at} />
        {p.website && (
          <>
            {' · '}
            <a href={p.website} target="_blank" rel="noreferrer">
              web
            </a>
          </>
        )}
        {p.github_url && (
          <>
            {' · '}
            <a href={p.github_url} target="_blank" rel="noreferrer">
              github
            </a>
          </>
        )}
        {p.twitter && <> · @{p.twitter.replace('@', '')}</>}
      </div>

      {p.description && (
        <p style={{ maxWidth: 720, marginTop: 0, color: 'var(--ink-2)' }}>{p.description.slice(0, 600)}</p>
      )}

      <div className="tile-row">
        <StatTile label="Alpha" value={<ScoreBadge value={score?.alpha} />} meta={`score ${score?.version ?? '—'}`} />
        <StatTile label="Final" value={<ScoreBadge value={score?.risk_adjusted} />} meta="ajustado por riesgo" />
        <StatTile label="Confianza" value={score?.confidence !== null && score !== null ? `${score.confidence.toFixed(0)}/100` : '—'} meta="cobertura de fuentes" />
        <StatTile label="MCAP" value={usd(market?.mcap_usd)} />
        <StatTile label="Liquidez" value={usd(market?.liquidity_usd)} />
        <StatTile label="Vol 24h" value={usd(market?.volume_24h_usd)} />
        <StatTile label="Precio" value={usd(market?.price_usd)} meta={<DeltaText value={market?.price_change_24h_pct} />} />
      </div>

      <div className="panel-grid">
        <div className="panel">
          <h3>Sub-scores</h3>
          <SubScoreBars subscores={score?.subscores} />
          {score && (
            <div style={{ marginTop: 10, color: 'var(--ink-3)', fontSize: 12 }}>
              score v{score.version} · calculado <Ago iso={score.computed_at} />
            </div>
          )}
        </div>

        <div className="panel">
          <h3>Crecimiento (features point-in-time)</h3>
          {(() => {
            const features = (score?.features ?? {}) as Record<string, unknown>
            const rows = GROWTH_KEYS.filter((g) => features[g.key] !== undefined && features[g.key] !== null)
            if (rows.length === 0) return <div className="state">Sin features todavía — hacen falta ~7 días de histórico.</div>
            return rows.map((g) => {
              const value = features[g.key] as number
              return (
                <div className="subscore-row" key={g.key} style={{ gridTemplateColumns: '110px 1fr 64px' }}>
                  <span className="name">{g.label}</span>
                  <span className="bar" />
                  <span className="val">
                    {g.unit === 'pct' ? pct(value) : value.toFixed(0)}
                  </span>
                </div>
              )
            })
          })()}
        </div>
      </div>

      <div className="panel" style={{ marginTop: 14 }}>
        <div className="tabs">
          {TABS.map((t) => (
            <button key={t} className={tab === t ? 'active' : ''} onClick={() => setTab(t)}>
              {t}
            </button>
          ))}
        </div>
        {scores.isError || markets.isError ? (
          <ErrorState>Error cargando la serie temporal.</ErrorState>
        ) : (
          <TrendChart key={tab} title={tabTitle(tab)} series={seriesByTab[tab]} />
        )}
      </div>

      <div className="panel-grid" style={{ marginTop: 14 }}>
        <SecurityPanel assessment={security.data?.[0] ?? null} symbol={primary?.symbol ?? p.name} />

        <div className="panel">
          <h3>🔮 Forecast experimental</h3>
          {!prediction && <div className="state">Sin predicción disponible.</div>}
          {prediction && (
            <>
              <div style={{ fontSize: 26, fontWeight: 700 }}>
                P(retorno positivo {prediction.horizon_days}d):{' '}
                <span style={{ color: 'var(--series-1)' }}>
                  {prediction.p_outperform !== null ? `${(prediction.p_outperform * 100).toFixed(0)}%` : '—'}
                </span>
              </div>
              <div style={{ color: 'var(--ink-3)', marginTop: 6 }}>
                modelo {prediction.model} · predicho <Ago iso={prediction.predicted_at} />
                {prediction.outcome && (
                  <>
                    {' '}· resuelto: {prediction.outcome.outperformed ? '✔ superó a BTC' : '✘ no superó'} (
                    {pct(prediction.outcome.token_return_pct)})
                  </>
                )}
              </div>
              <div className="disclaimer">
                ⚠ Prior heurístico, no un modelo entrenado. No es consejo financiero.
              </div>
            </>
          )}
        </div>
      </div>

      <div className="panel" style={{ marginTop: 14 }}>
        <h3>📰 Noticias</h3>
        {news.isPending && <LoadingSkeleton rows={3} />}
        {news.data !== undefined && news.data.length === 0 && <div className="state">Sin noticias almacenadas.</div>}
        {news.data?.map((item, i) => (
          <div key={i} className="finding" style={{ alignItems: 'baseline' }}>
            <span className="sev" style={{ color: 'var(--ink-3)' }}>
              {ago(item.published_at)}
            </span>
            <span>
              <a href={item.url} target="_blank" rel="noreferrer">
                {item.title.length > 120 ? `${item.title.slice(0, 120)}…` : item.title}
              </a>{' '}
              <span style={{ color: 'var(--ink-3)' }}>— {item.source ?? '—'}</span>
            </span>
          </div>
        ))}
      </div>

      <div className="panel" style={{ marginTop: 14 }}>
        <h3>⚠ Alertas del proyecto</h3>
        {alerts.data !== undefined && alerts.data.length === 0 && <div className="state">Sin alertas.</div>}
        {alerts.data?.map((a, i) => (
          <div key={i} className="finding">
            <span className="sev" style={{ color: nivelColor(a.level) }}>
              {a.level.toUpperCase()}
            </span>
            <span>
              {a.message} <span style={{ color: 'var(--ink-3)' }}>· <Ago iso={a.created_at} /></span>
            </span>
          </div>
        ))}
      </div>

      <p className="footer-note">
        <Link to="/">← volver al ranking</Link> · operaciones desde la CLI: <code>cta inspect {primary?.symbol ?? p.slug}</code>
      </p>
    </div>
  )
}

function tabTitle(tab: Tab): string {
  switch (tab) {
    case 'Score':
      return 'Histórico de score (0-100)'
    case 'Precio':
      return 'Histórico de precio (USD)'
    case 'Liquidez':
      return 'Histórico de liquidez (USD)'
    case 'Fundamentales':
      return 'TVL (DefiLlama)'
  }
}

function nivelColor(level: string): string {
  switch (level) {
    case 'good':
      return 'var(--status-good)'
    case 'warn':
      return 'var(--status-warning)'
    case 'critical':
      return 'var(--status-critical)'
    default:
      return 'var(--status-info)'
  }
}
