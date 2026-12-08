import type { HistoryTurn } from '../../types/api'
import type { AskEvent, EventMap } from '../../types/events'
import type { TimelineItem, Turn } from '../../types/turn'

/** Insert or replace a timeline item with the same type and id (a "running" item becomes its outcome). */
function upsert(timeline: TimelineItem[], item: TimelineItem): TimelineItem[] {
  const i = timeline.findIndex((t) => t.type === item.type && t.data.id === item.data.id)
  if (i < 0) return [...timeline, item]
  const next = timeline.slice()
  next[i] = item
  return next
}

/** Pure: apply one SSE event to a turn. Events at or below the last seen sequence number are duplicates. */
export function applyEvent(turn: Turn, ev: AskEvent): Turn {
  if (ev.seq && ev.seq <= turn.lastSeq) return turn
  const t = { ...turn, lastSeq: ev.seq || turn.lastSeq }
  switch (ev.name) {
    case 'run': return { ...t, runId: ev.data.run_id, kind: ev.data.kind }
    case 'activity': return { ...t, timeline: upsert(t.timeline, { type: 'activity', data: ev.data }) }
    case 'step': return { ...t, timeline: upsert(t.timeline, { type: 'step', data: ev.data }) }
    case 'result': return { ...t, result: ev.data }
    case 'token': return { ...t, answer: t.answer + ev.data.text }
    case 'cannot_answer': return { ...t, cannotAnswer: ev.data.reason }
    case 'error': return { ...t, error: ev.data }
    case 'done': return { ...t, done: ev.data }
  }
}

export const toEvent = <K extends keyof EventMap>(name: K, data: EventMap[K], seq: number) =>
  ({ name, data, seq }) as AskEvent

export function newTurn(question: string, editedSql?: string): Turn {
  return { id: Date.now() + Math.random(), question, editedSql, lastSeq: 0, timeline: [], answer: '' }
}

/** A turn whose stream ended without `done` lost its connection. */
export function finalize(turn: Turn): Turn {
  if (turn.done || turn.error) return turn
  return { ...turn, error: { code: 'network', message: 'The connection closed before the answer finished.',
                             retryable: true } }
}

export const isPending = (turn: Turn) => !turn.done && !(turn.error && !turn.result)

/** The SQL behind the shown answer: the result's, else the last step's (e.g. a failed or blocked query). */
export function finalSql(turn: Turn): string | undefined {
  if (turn.result?.sql) return turn.result.sql
  const steps = turn.timeline.filter((i) => i.type === 'step')
  return steps.length ? steps[steps.length - 1].data.sql : turn.error?.sql ?? undefined
}

/** Earlier finished turns as context for a follow-up (most recent last). */
export function historyOf(turns: Turn[], max = 3): HistoryTurn[] {
  return turns
    .filter((t) => t.done && !t.editedSql)
    .slice(-max)
    .map((t) => ({ question: t.question, sql: t.result?.sql ?? null, answer: (t.answer || t.cannotAnswer || '').slice(0, 1500) }))
}
