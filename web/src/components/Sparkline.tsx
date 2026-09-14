import { Line, LineChart, ResponsiveContainer, YAxis } from 'recharts'

/** Sparkline de una serie sin ejes (solo la forma). Hue serie-1. */
export function Sparkline({ points, height = 28, width = 96 }: { points: { v: number }[]; height?: number; width?: number }) {
  if (points.length < 2) {
    return <span style={{ color: 'var(--ink-3)' }}>—</span>
  }
  return (
    <ResponsiveContainer width={width} height={height}>
      <LineChart data={points} margin={{ top: 4, right: 2, bottom: 4, left: 2 }}>
        <YAxis hide domain={['dataMin', 'dataMax']} />
        <Line type="monotone" dataKey="v" stroke="var(--series-1)" strokeWidth={2} dot={false} isAnimationActive={false} />
      </LineChart>
    </ResponsiveContainer>
  )
}
