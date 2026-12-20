// Pass-rate trend: plain SVG (no chart library), 80% dashed threshold, drift marker. Table alternative for screen readers.
import type { DriftAlert, TrendPoint } from './types'

export const TREND_THRESHOLD = 80

export interface SparkGeometry {
  points: { x: number; y: number; p: TrendPoint }[]
  path: string
  thresholdY: number
}

export function sparkGeometry(trend: TrendPoint[], width: number, height: number, pad = 8): SparkGeometry {
  const n = trend.length
  const x = (i: number) => (n <= 1 ? width / 2 : pad + (i * (width - 2 * pad)) / (n - 1))
  const y = (v: number) => pad + ((100 - Math.max(0, Math.min(100, v))) * (height - 2 * pad)) / 100
  const points = trend.map((p, i) => ({ x: x(i), y: y(p.passRate), p }))
  const path = points.map((pt, i) => `${i === 0 ? 'M' : 'L'}${pt.x.toFixed(1)},${pt.y.toFixed(1)}`).join(' ')
  return { points, path, thresholdY: y(TREND_THRESHOLD) }
}

export function Sparkline({ trend, drift }: { trend: TrendPoint[]; drift: DriftAlert | null }) {
  const W = 560
  const H = 120
  const g = sparkGeometry(trend, W, H)
  const label = `Pass rate by day: ${trend.map((p) => `${p.date} ${Math.round(p.passRate)}%`).join(', ')}.`
  return (
    <div className="mon-spark">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label} className="mon-spark-svg">
        <line x1="0" x2={W} y1={g.thresholdY} y2={g.thresholdY} stroke="var(--text-subtle)" strokeDasharray="4 4" strokeWidth="1" />
        <path d={g.path} fill="none" stroke="var(--accent)" strokeWidth="2" />
        {g.points.map((pt) => {
          const alert = drift && pt.p.date >= drift.since
          return (
            <circle
              key={pt.p.date}
              cx={pt.x}
              cy={pt.y}
              r={alert ? 5 : 3}
              fill={alert ? 'none' : 'var(--accent)'}
              stroke={alert ? 'var(--bad)' : 'none'}
              strokeWidth="2"
             
            />
          )
        })}
      </svg>
      <div className="mon-spark-axis subtle" aria-hidden="true">
        <span>{trend[0]?.date}</span>
        <span>dashed line = {TREND_THRESHOLD}%</span>
        <span>{trend[trend.length - 1]?.date}</span>
      </div>
      <details className="mon-details">
        <summary>Show as table</summary>
        <table className="mon-table">
          <caption className="sr-only">Pass rate by day</caption>
          <thead>
            <tr>
              <th scope="col">Date</th>
              <th scope="col">Calls</th>
              <th scope="col">Passed all checks</th>
              <th scope="col">Pass rate</th>
            </tr>
          </thead>
          <tbody>
            {trend.map((p) => (
              <tr key={p.date}>
                <td>{p.date}</td>
                <td className="tabular">{p.calls}</td>
                <td className="tabular">{p.passed}</td>
                <td className="tabular">{Math.round(p.passRate)}%</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </div>
  )
}
