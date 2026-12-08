/**
 * SSE event contract of POST /api/ask. Mirrors backend/app/agent/events.py — change both together.
 * Order: run → (activity | step)* → [result] → token* → (cannot_answer | error)? → done.
 * `activity` and `step` are upserts by `id`; every SSE message has an increasing `id` (sequence number).
 */
export type Cell = string | number | boolean | null

export interface RunEvent {
  run_id: string
  kind: 'data' | 'conversation' | 'user_sql'
}

export interface ActivityEvent {
  id: string
  kind: 'route' | 'plan' | 'cache' | 'answer' | 'check'
  label: string
  state: 'running' | 'done' | 'failed'
  ms?: number
  detail?: string
}

export interface StepEvent {
  id: string
  tool: string
  status: 'running' | 'ok' | 'error' | 'repeat' | 'blocked'
  sql: string
  purpose: string
  row_count?: number
  ms?: number
  detail?: string
  preview?: { columns: string[]; rows: Cell[][] }
}

export interface ChartSpec {
  type: 'line' | 'bar' | 'table'
  x: string | null
  y: string[]
  title: string
}

export interface ResultEvent {
  columns: string[]
  rows: Cell[][]
  row_count: number
  truncated: boolean
  sql: string | null
  chart: ChartSpec
}

export interface ErrorEvent {
  code: string
  message: string
  sql?: string | null
  retryable?: boolean
}

export interface DoneEvent {
  status: string
  latency_ms: number
  cache_hit: boolean
  llm_calls: number
  prompt_tokens: number
  completion_tokens: number
  steps: number
  stop_reason: string
}

export interface EventMap {
  run: RunEvent
  activity: ActivityEvent
  step: StepEvent
  result: ResultEvent
  token: { text: string }
  cannot_answer: { reason: string }
  error: ErrorEvent
  done: DoneEvent
}

export type AskEvent = { [K in keyof EventMap]: { name: K; data: EventMap[K]; seq: number } }[keyof EventMap]

export const isKnownEvent = (name: string): name is keyof EventMap =>
  ['run', 'activity', 'step', 'result', 'token', 'cannot_answer', 'error', 'done'].includes(name)
