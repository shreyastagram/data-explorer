/** Typed client for the backend API. */
import type { About, HistoryTurn, Stats } from '../types/api'
import { ApiFailure, getJson, postSse, type SseHandler } from './sse'

export { ApiFailure }
export type { SseHandler }

/** Ask a question (or run user-edited SQL) with the conversation so far; events stream to `onEvent`. */
export const askStream = (question: string, sql: string | undefined, history: HistoryTurn[], onEvent: SseHandler,
                          signal: AbortSignal) => postSse('/api/ask', { question, sql, history }, onEvent, signal)

export const fetchStats = () => getJson<Stats>('/api/stats')
export const fetchAbout = () => getJson<About>('/api/about')
