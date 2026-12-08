import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { fmtCompact, fmtLabel } from '../../lib/format'
import { useMediaQuery } from '../../lib/useMediaQuery'
import type { QueryResult } from '../../types/api'
import { AXIS, GRID_COLOR, MAX_VISIBLE_ROWS, SERIES_COLORS as SERIES } from './chartTheme'

export type ChartKind = 'line' | 'bar'

const pretty = (c: string) => c.replace(/_/g, ' ')

interface TipProps {
  active?: boolean
  label?: unknown
  payload?: ReadonlyArray<{ dataKey?: unknown; color?: string; value?: unknown }>
}

function ChartTooltip({ active, payload, label }: TipProps) {
  if (!active || !payload?.length) return null
  return (
    <div className="rounded-xl bg-white/95 px-3 py-2 text-xs shadow-xl ring-1 ring-zinc-200 backdrop-blur">
      <p className="mb-1 font-semibold text-zinc-900">{fmtLabel(label)}</p>
      {payload.map((p) => (
        <p key={String(p.dataKey)} className="flex items-center gap-2 text-zinc-600">
          <span className="size-2 rounded-full" style={{ background: p.color }} />
          {pretty(String(p.dataKey))}
          <span className="ml-auto pl-3 font-medium tabular-nums text-zinc-900">{fmtLabel(p.value)}</span>
        </p>
      ))}
    </div>
  )
}

type Row = Record<string, unknown>

const peak = (data: Row[], y: string) => Math.max(...data.map((d) => Math.abs(Number(d[y]) || 0)), 1e-9)

/** Area (time series) or bar chart of a result. One y-axis only: series of very different scale (e.g. miles vs
 *  dollars) become small multiples, one compact chart each, instead of a second axis. Series beyond 3 → table. */
export default function ResultChart({ result, kind }: { result: QueryResult; kind: ChartKind }) {
  const { chart, columns, rows } = result
  const ys = chart.y.slice(0, SERIES.length)
  const data: Row[] = rows.slice(0, MAX_VISIBLE_ROWS).map((r) => Object.fromEntries(columns.map((c, i) => [c, r[i]])))
  const peaks = ys.map((y) => peak(data, y))
  if (ys.length > 1 && Math.max(...peaks) / Math.min(...peaks) > 4) {
    return (
      <div className="space-y-4">
        {ys.map((y, i) => (
          <div key={y}>
            <p className="mb-1 flex items-center gap-1.5 text-xs font-medium capitalize text-zinc-600">
              <span className="size-2 rounded-full" style={{ background: SERIES[i] }} />{pretty(y)}
            </p>
            <SeriesChart data={data} x={chart.x!} ys={[y]} colors={[SERIES[i]]} kind={kind} compact />
          </div>
        ))}
      </div>
    )
  }
  return <SeriesChart data={data} x={chart.x!} ys={ys} colors={SERIES} kind={kind} />
}

interface SeriesProps { data: Row[]; x: string; ys: string[]; colors: string[]; kind: ChartKind; compact?: boolean }

function SeriesChart({ data, x, ys, colors, kind, compact }: SeriesProps) {
  const wide = useMediaQuery('(min-width: 640px)')
  const SERIES = colors
  const multi = ys.length > 1
  const height = compact ? (wide ? 180 : 150) : wide ? 300 : 240
  const tooltip = <Tooltip content={(p) => <ChartTooltip {...(p as TipProps)} />} cursor={{ fill: '#f4f4f5', stroke: '#d4d4d8' }} />
  const legend = multi && (
    <Legend verticalAlign="top" align="right" height={28} iconType="circle" iconSize={8}
            formatter={(v) => <span className="text-xs text-zinc-600">{pretty(String(v))}</span>} />
  )
  const yAxis = <YAxis {...AXIS} axisLine={false} tickFormatter={fmtCompact} width={48} />

  if (kind === 'line') {
    return (
      <ResponsiveContainer width="100%" height={height}>
        <AreaChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
          <defs>
            {ys.map((y, i) => (
              <linearGradient key={y} id={`fill-${y}`} x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor={SERIES[i]} stopOpacity={multi ? 0.12 : 0.22} />
                <stop offset="100%" stopColor={SERIES[i]} stopOpacity={0} />
              </linearGradient>
            ))}
          </defs>
          <CartesianGrid vertical={false} stroke={GRID_COLOR} />
          <XAxis dataKey={x} {...AXIS} axisLine={{ stroke: '#e4e4e7' }} tickFormatter={fmtLabel} minTickGap={wide ? 24 : 12} />
          {yAxis}
          {tooltip}
          {legend}
          {ys.map((y, i) => (
            <Area key={y} type="monotone" dataKey={y} stroke={SERIES[i]} strokeWidth={2} fill={`url(#fill-${y})`}
                  isAnimationActive={false}
                  dot={data.length <= 31 ? { r: 3, strokeWidth: 2, fill: '#fff' } : false}
                  activeDot={{ r: 5, strokeWidth: 2, stroke: '#fff' }} />
          ))}
        </AreaChart>
      </ResponsiveContainer>
    )
  }
  // Long category names (zones) read better as horizontal bars.
  const horizontal = !multi && data.some((d) => String(d[x] ?? '').length > 10)
  const labelWidth = wide ? 170 : 124
  return (
    <ResponsiveContainer width="100%" height={horizontal ? Math.max(200, data.length * 30) : height}>
      <BarChart data={data} layout={horizontal ? 'vertical' : 'horizontal'} barGap={2} barCategoryGap="22%"
                margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
        <CartesianGrid vertical={horizontal} horizontal={!horizontal} stroke={GRID_COLOR} />
        {horizontal ? (
          <>
            <XAxis type="number" {...AXIS} axisLine={false} tickFormatter={fmtCompact} />
            <YAxis type="category" dataKey={x} {...AXIS} axisLine={false} width={labelWidth} interval={0}
                   tickFormatter={(v) => { const s = String(v); return s.length > (wide ? 26 : 24) ? `${s.slice(0, wide ? 25 : 23)}…` : s }} />
          </>
        ) : (
          <>
            <XAxis dataKey={x} {...AXIS} axisLine={{ stroke: '#e4e4e7' }} tickFormatter={fmtLabel} minTickGap={8} />
            {yAxis}
          </>
        )}
        {tooltip}
        {legend}
        {ys.map((y, i) => (
          <Bar key={y} dataKey={y} fill={SERIES[i]} maxBarSize={34} isAnimationActive={false}
               radius={horizontal ? [0, 4, 4, 0] : [4, 4, 0, 0]} />
        ))}
      </BarChart>
    </ResponsiveContainer>
  )
}
