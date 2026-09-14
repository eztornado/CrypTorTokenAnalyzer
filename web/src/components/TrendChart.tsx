import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

export interface TrendSeries {
  /** Identificador del campo en data[].value. */
  key: string
  label: string
  color: 'series-1' | 'series-2'
  points: { t: string; value: number }[]
}

const SERIES_VAR: Record<string, string> = {
  'series-1': 'var(--series-1)',
  'series-2': 'var(--series-2)',
}

function formatDate(iso: string): string {
  const d = new Date(iso)
  return d.toLocaleDateString('es-ES', { day: '2-digit', month: 'short' })
}

function fmtValue(v: number): string {
  const magnitude = Math.abs(v)
  if (magnitude >= 1e9) return `${(v / 1e9).toFixed(2)}B`
  if (magnitude >= 1e6) return `${(v / 1e6).toFixed(2)}M`
  if (magnitude >= 1e3) return `${(v / 1e3).toFixed(1)}K`
  if (magnitude > 0 && magnitude < 1) return v.toPrecision(3)
  return v.toFixed(0)
}

/**
 * Línea temporal con crosshair+tooltip (obligatorio por defecto).
 * 1 serie → sin leyenda (el título la nombra); ≥2 → leyenda + trazo 2px.
 */
export function TrendChart({ series, title }: { series: TrendSeries[]; title: string }) {
  const withData = series.filter((s) => s.points.length >= 2)
  if (withData.length === 0) {
    return <div className="state">Serie insuficiente — quedan pocas observaciones todavía.</div>
  }

  // Eje temporal común: unión de los timestamps de todas las series.
  const times = [...new Set(withData.flatMap((s) => s.points.map((p) => p.t)))].sort()
  const data = times.map((t) => {
    const row: Record<string, number | null | string> = { t, label: formatDate(t) }
    for (const s of withData) {
      const point = s.points.find((p) => p.t === t)
      row[s.key] = point ? point.value : null
    }
    return row
  })

  const connectNulls = true

  return (
    <div>
      <div style={{ display: 'flex', alignItems: 'baseline', gap: 10, marginBottom: 4 }}>
        <strong>{title}</strong>
        {withData.length > 1 && (
          <span style={{ display: 'flex', gap: 12 }}>
            {withData.map((s) => (
              <span key={s.key} style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                <span
                  style={{
                    width: 12,
                    height: 2,
                    background: SERIES_VAR[s.color],
                    display: 'inline-block',
                  }}
                  aria-hidden
                />
                <span style={{ color: 'var(--ink-2)', fontSize: 12.5 }}>{s.label}</span>
              </span>
            ))}
          </span>
        )}
      </div>
      <div className="chart-box">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} margin={{ top: 8, right: 12, bottom: 4, left: 4 }}>
            <CartesianGrid stroke="var(--grid)" strokeDasharray="0" vertical={false} />
            <XAxis
              dataKey="label"
              tick={{ fill: 'var(--ink-3)', fontSize: 11 }}
              tickLine={false}
              axisLine={{ stroke: 'var(--grid)' }}
              minTickGap={28}
            />
            <YAxis
              tick={{ fill: 'var(--ink-3)', fontSize: 11 }}
              tickLine={false}
              axisLine={false}
              width={52}
              tickFormatter={(v: number) => fmtValue(v)}
              domain={['auto', 'auto']}
            />
            <Tooltip
              contentStyle={{
                background: 'var(--surface-2)',
                border: '1px solid var(--border)',
                borderRadius: 8,
                color: 'var(--ink)',
              }}
              labelStyle={{ color: 'var(--ink-3)' }}
              formatter={(value) => (typeof value === 'number' ? fmtValue(value) : String(value))}
            />
            {withData.map((s) => (
              <Line
                key={s.key}
                type="monotone"
                dataKey={s.key}
                name={s.label}
                stroke={SERIES_VAR[s.color]}
                strokeWidth={2}
                dot={false}
                activeDot={{ r: 4, strokeWidth: 0 }}
                connectNulls={connectNulls}
                isAnimationActive={false}
              />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  )
}
