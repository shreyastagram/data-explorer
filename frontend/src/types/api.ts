/** JSON payloads of the backend's GET endpoints. Streaming events are in events.ts. */
export type { Cell, ChartSpec, ResultEvent as QueryResult } from './events'

export interface Stats {
  total_trips: number
  latest_pickup: string | null
  streamed_rows: number
  rows_last_minute: number
  rejected_rows: number
  queue: number | null
  dlq: number | null
}

export interface About {
  name: string
  dataset: string
  tables: { name: string; description: string; columns: string[] }[]
  capabilities: string[]
  limits: string
  examples: string[]
  model: { provider: string; name: string }
}

/** A finished earlier turn, sent with the next question so follow-ups have context. */
export interface HistoryTurn {
  question: string
  sql?: string | null
  answer?: string | null
}
