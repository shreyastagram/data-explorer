import { useState } from 'react'
import Icon from '../../../components/ui/Icon'
import type { ActivityEvent, StepEvent } from '../../../types/events'
import type { TimelineItem } from '../../../types/turn'
import ResultTable from '../../results/ResultTable'

const DOT = {
  running: 'bg-indigo-500 ring-4 ring-indigo-100 animate-pulse',
  done: 'bg-emerald-500', ok: 'bg-emerald-500',
  failed: 'bg-amber-500', error: 'bg-amber-500',
  repeat: 'bg-zinc-400', blocked: 'bg-rose-500',
} as const

const secs = (ms?: number) => (ms === undefined ? '' : ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`)

function Row({ state, last, children }: { state: keyof typeof DOT; last: boolean; children: React.ReactNode }) {
  return (
    <li className="relative pb-3 pl-6 last:pb-0">
      {!last && <span className="absolute left-[4.5px] top-4 h-[calc(100%-0.75rem)] w-px bg-zinc-200" aria-hidden />}
      <span className={`absolute left-0 top-1.5 size-2.5 rounded-full ${DOT[state]}`} aria-hidden />
      {children}
    </li>
  )
}

function ActivityRow({ a, last }: { a: ActivityEvent; last: boolean }) {
  return (
    <Row state={a.state} last={last}>
      <p className="text-zinc-700">
        {a.label}{a.state === 'running' && '…'}
        {a.detail && <span className="text-zinc-400"> · {a.detail}</span>}
        {a.ms !== undefined && <span className="ml-2 tabular-nums text-zinc-400">{secs(a.ms)}</span>}
      </p>
    </Row>
  )
}

const STEP_TEXT: Record<StepEvent['status'], (s: StepEvent) => string> = {
  running: () => 'running…',
  ok: (s) => `${(s.row_count ?? 0).toLocaleString('en-US')} row${s.row_count === 1 ? '' : 's'}`,
  error: () => 'failed, retrying with the error',
  repeat: () => 'repeated query, skipped',
  blocked: () => 'blocked by guardrails',
}

function StepRow({ s, last }: { s: StepEvent; last: boolean }) {
  const [open, setOpen] = useState(false)
  return (
    <Row state={s.status} last={last}>
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open}
              className="group flex w-full items-start gap-2 text-left text-zinc-700">
        <span className="shrink-0 rounded-md bg-indigo-50 px-1.5 py-0.5 font-mono text-[10px] font-medium text-indigo-700 ring-1 ring-indigo-100">{s.tool}</span>
        <span className="min-w-0 flex-1">
          <span className="text-zinc-800">{s.purpose || s.id}</span>
          <span className="text-zinc-400"> · {STEP_TEXT[s.status](s)}</span>
          {s.ms !== undefined && <span className="ml-2 tabular-nums text-zinc-400">{secs(s.ms)}</span>}
        </span>
        <Icon name="chevron" className={`mt-0.5 size-3.5 shrink-0 text-zinc-400 transition group-hover:text-zinc-600 ${open ? 'rotate-90' : ''}`} />
      </button>
      {open && (
        <div className="mt-2 space-y-2">
          <pre className="overflow-x-auto whitespace-pre-wrap rounded-lg bg-zinc-950 p-3 font-mono text-[11px] leading-relaxed text-zinc-100">{s.sql}</pre>
          {s.preview && s.preview.columns.length > 0 && (
            <ResultTable columns={s.preview.columns} rows={s.preview.rows} total={s.row_count} compact />
          )}
        </div>
      )}
      {s.detail && s.status !== 'ok' && <p className="mt-1 break-words text-amber-700">{s.detail}</p>}
    </Row>
  )
}

/** What the assistant did, as it happened: model decisions and tool runs. Open while working, folds when done. */
export default function ActivityTimeline({ items, live }: { items: TimelineItem[]; live: boolean }) {
  const [manual, setManual] = useState<boolean | null>(null)  // null: follow live (open while working)
  const open = manual ?? live
  const setOpen = (v: boolean) => setManual(v)
  if (!items.length) return null
  const steps = items.filter((i) => i.type === 'step').length
  const total = items.reduce((n, i) => n + (i.data.ms ?? 0), 0)
  return (
    <section className="text-xs">
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open}
              className="inline-flex items-center gap-1.5 rounded-full bg-zinc-100 px-3 py-1.5 font-medium text-zinc-600 transition hover:bg-zinc-200/70">
        {live ? <span className="size-3 animate-spin rounded-full border-2 border-zinc-300 border-t-indigo-600" aria-hidden />
              : <Icon name="activity" className="size-3.5 text-indigo-500" />}
        {live ? 'Working' : `${steps ? `${steps} ${steps === 1 ? 'query' : 'queries'}` : 'Activity'} · ${secs(total)}`}
        <Icon name="chevron" className={`size-3 transition ${open ? 'rotate-90' : ''}`} />
      </button>
      {open && (
        <ol className="mt-3 border-l-0 pl-1" aria-live="polite">
          {items.map((i, n) => (i.type === 'step'
            ? <StepRow key={`s-${i.data.id}`} s={i.data} last={n === items.length - 1} />
            : <ActivityRow key={`a-${i.data.id}`} a={i.data} last={n === items.length - 1} />))}
        </ol>
      )}
    </section>
  )
}
