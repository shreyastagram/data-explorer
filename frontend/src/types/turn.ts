import type { ActivityEvent, DoneEvent, ErrorEvent, ResultEvent, RunEvent, StepEvent } from './events'

/** What the assistant did, in order: model decisions and tool runs (upserted by id). */
export type TimelineItem = { type: 'activity'; data: ActivityEvent } | { type: 'step'; data: StepEvent }

/** One question and everything streamed back for it. */
export interface Turn {
  id: number
  question: string
  editedSql?: string
  kind?: RunEvent['kind']
  runId?: string
  lastSeq: number
  timeline: TimelineItem[]
  result?: ResultEvent
  answer: string
  error?: ErrorEvent
  cannotAnswer?: string
  done?: DoneEvent
}
