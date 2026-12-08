import Callout from '../../../components/ui/Callout'
import Icon from '../../../components/ui/Icon'
import Markdown from '../../../components/ui/Markdown'
import Skeleton from '../../../components/ui/Skeleton'
import type { Turn } from '../../../types/turn'
import ResultView from '../../results/ResultView'
import { ERROR_TITLES } from '../constants'
import { finalSql, isPending } from '../turnReducer'
import ActivityTimeline from './ActivityTimeline'
import SqlBlock from './SqlBlock'
import TurnFooter from './TurnFooter'

interface Props {
  turn: Turn
  busy: boolean
  isLast: boolean
  onRunSql: (question: string, sql: string) => void
  onRetry: (turn: Turn) => void
}

export function Avatar() {
  return (
    <span className="hidden size-8 shrink-0 place-items-center rounded-xl sm:grid bg-gradient-to-br from-indigo-500 to-violet-600 text-white shadow-sm shadow-indigo-500/30">
      <Icon name="sparkle" className="size-4" />
    </span>
  )
}

/** One question and its streamed answer: activity, result card, explanation, SQL, errors, actions. */
export default function TurnView({ turn, busy, isLast, onRunSql, onRetry }: Props) {
  const pending = isPending(turn)
  const sql = finalSql(turn)
  const data = turn.kind !== 'conversation'
  const querying = pending && data && !turn.result && !turn.answer && !turn.error
  const writing = pending && !!turn.answer
  const check = turn.timeline.find((i) => i.type === 'activity' && i.data.id === 'check')
  const uncheckedNote = check?.type === 'activity' && check.data.state === 'failed' ? check.data.detail : undefined

  return (
    <article className="space-y-4">
      <div className="flex justify-end pl-8 sm:pl-10">
        <p className="max-w-[90%] whitespace-pre-wrap break-words rounded-2xl rounded-br-md bg-gradient-to-br from-indigo-600 to-violet-600 px-4 py-2.5 text-[15px] text-white shadow-sm shadow-indigo-600/20 sm:max-w-[80%]">
          {turn.editedSql ? 'Run my edited SQL' : turn.question}
        </p>
      </div>

      <div className="flex gap-3">
        <Avatar />
        <div className="min-w-0 flex-1 space-y-4 pt-1">
          {data && <ActivityTimeline items={turn.timeline} live={pending} />}
          {pending && !turn.timeline.length && !turn.answer && (
            <div className="flex gap-1.5 py-2" role="status" aria-label="Thinking">
              {[0, 150, 300].map((d) => <span key={d} className="size-2 animate-bounce rounded-full bg-indigo-400" style={{ animationDelay: `${d}ms` }} />)}
            </div>
          )}

          {querying && turn.timeline.length > 0 && (
            <div className="space-y-2 rounded-2xl bg-white p-4 ring-1 ring-zinc-200/80">
              <Skeleton className="h-4 w-48" />
              <Skeleton className="h-44 w-full" />
            </div>
          )}

          {turn.result && (
            <div className="rounded-2xl bg-white p-3 shadow-sm ring-1 ring-zinc-200/80 sm:p-4">
              <ResultView result={turn.result} />
            </div>
          )}

          {turn.answer && (
            <Markdown text={turn.answer} trailing={writing &&
              <span className="ml-0.5 inline-block h-4 w-1.5 animate-pulse rounded-sm bg-indigo-400 align-middle" aria-hidden />} />
          )}

          {uncheckedNote && (
            <p className="flex items-start gap-1.5 rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-800 ring-1 ring-amber-200">
              <Icon name="alert" className="mt-px size-3.5 shrink-0 text-amber-500" />
              <span>Some figures in this explanation are {uncheckedNote}. Check them against the chart or table.</span>
            </p>
          )}

          {turn.cannotAnswer && (turn.done?.status === 'blocked' ? (
            // A refused request to change data: not a gap in the dataset, so no "available data" hint.
            <Callout tone="warning" title="Not allowed: the data is read-only">
              <p className="mt-1">{turn.cannotAnswer}</p>
            </Callout>
          ) : (
            <Callout tone="info" title="That isn't in this dataset">
              <p className="mt-1">{turn.cannotAnswer}</p>
              <p className="mt-1 text-xs opacity-80">
                Available: NYC yellow-taxi trips in January 2026 (times, zones, distances, fares, tips, payment types).
              </p>
            </Callout>
          ))}

          {turn.error && (
            <Callout tone={turn.error.code === 'stopped' ? 'warning' : 'error'}
                     title={ERROR_TITLES[turn.error.code] ?? 'Something went wrong'}>
              <p className="mt-1 break-words">{turn.error.message}</p>
              {turn.error.retryable && isLast && !busy && (
                <button type="button" onClick={() => onRetry(turn)}
                        className="mt-2.5 inline-flex items-center gap-1.5 rounded-lg bg-white px-3 py-1.5 text-xs font-medium text-zinc-800 shadow-sm ring-1 ring-zinc-200 transition hover:bg-zinc-50">
                  <Icon name="refresh" className="size-3.5" />Try again
                </button>
              )}
            </Callout>
          )}

          {sql && !pending && (
            <details className="group">
              <summary className="inline-flex cursor-pointer list-none items-center gap-1.5 text-xs font-medium text-zinc-500 transition hover:text-zinc-800">
                <Icon name="code" className="size-3.5" />
                SQL behind this answer{turn.done?.cache_hit && ' · saved plan'}
                <Icon name="chevron" className="size-3 transition group-open:rotate-90" />
              </summary>
              <div className="mt-2">
                <SqlBlock sql={sql} disabled={busy} onRun={(edited) => onRunSql(turn.question, edited)} />
              </div>
            </details>
          )}

          {turn.done && <TurnFooter done={turn.done} runId={turn.runId} answer={turn.answer} />}
        </div>
      </div>
    </article>
  )
}
