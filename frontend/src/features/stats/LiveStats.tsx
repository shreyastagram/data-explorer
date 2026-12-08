import { fmtCell } from '../../lib/format'
import type { Stats } from '../../types/api'
import { useLiveStats } from './useLiveStats'

const n = (v: number) => v.toLocaleString('en-US')
const orNa = (v: number | null) => (v === null ? 'n/a' : n(v))

function items(s: Stats) {
  const live = s.rows_last_minute > 0
  return [
    { label: 'Trips', value: n(s.total_trips) },
    { label: live ? 'Ingesting / min' : 'Stream idle', value: `+${n(s.rows_last_minute)}`, tone: live ? 'live' : undefined },
    { label: 'Latest pickup', value: s.latest_pickup ? fmtCell(s.latest_pickup) : '—' },
    { label: 'Rejected rows', value: n(s.rejected_rows) },
    { label: 'Queue', value: orNa(s.queue) },
    { label: 'Dead letters', value: orNa(s.dlq), tone: s.dlq ? 'alert' : undefined },
  ] as const
}

const Dot = ({ tone }: { tone?: string }) =>
  tone === 'live' ? <span className="size-1.5 animate-pulse rounded-full bg-emerald-500" aria-hidden />
    : tone === 'alert' ? <span className="size-1.5 rounded-full bg-rose-500" aria-hidden /> : null

/** Sidebar version: a vertical list of pipeline numbers. */
export function StatsPanel() {
  const { stats, error } = useLiveStats()
  return (
    <section className="space-y-2">
      <h2 className="flex items-center justify-between px-1 text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
        Live pipeline
        {error && <span className="normal-case tracking-normal text-rose-500">offline</span>}
      </h2>
      {!stats ? (
        <p className="px-1 text-xs text-zinc-400">{error ? 'Backend not reachable' : 'Loading…'}</p>
      ) : (
        <dl className="divide-y divide-zinc-100 rounded-xl bg-white ring-1 ring-zinc-200/80">
          {items(stats).map((i) => (
            <div key={i.label} className="flex items-center justify-between gap-2 px-3 py-2 text-xs">
              <dt className="flex items-center gap-1.5 text-zinc-500"><Dot tone={'tone' in i ? i.tone : undefined} />{i.label}</dt>
              <dd className="font-medium tabular-nums text-zinc-900">{i.value}</dd>
            </div>
          ))}
        </dl>
      )}
    </section>
  )
}

/** Mobile version: one horizontally scrollable row of chips. */
export function StatsStrip() {
  const { stats, error } = useLiveStats()
  if (!stats) return error ? <p className="px-4 text-xs text-rose-500">Live stats offline</p> : null
  return (
    <div className="flex gap-2 overflow-x-auto px-4 pb-2 [scrollbar-width:none]">
      {items(stats).map((i) => (
        <span key={i.label} className="flex shrink-0 items-center gap-1.5 rounded-full bg-white px-2.5 py-1 text-[11px] ring-1 ring-zinc-200">
          <Dot tone={'tone' in i ? i.tone : undefined} />
          <span className="text-zinc-500">{i.label}</span>
          <span className="font-medium tabular-nums text-zinc-900">{i.value}</span>
        </span>
      ))}
    </div>
  )
}
