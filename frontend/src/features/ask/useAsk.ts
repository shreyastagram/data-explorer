import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiFailure, askStream } from '../../api'
import { isKnownEvent } from '../../types/events'
import type { Turn } from '../../types/turn'
import { applyEvent, finalize, historyOf, newTurn, toEvent } from './turnReducer'

/** Conversation state: ask (with the earlier turns as context), stream events into the turn, stop, retry, clear. */
export function useAsk() {
  const [turns, setTurns] = useState<Turn[]>([])
  const [busy, setBusy] = useState(false)
  const abortRef = useRef<AbortController | null>(null)
  const turnsRef = useRef<Turn[]>([])
  useEffect(() => {
    turnsRef.current = turns
  }, [turns])

  const ask = useCallback(async (question: string, sql?: string) => {
    if (!question.trim() || busy) return
    const history = historyOf(turnsRef.current)
    const turn = newTurn(question.trim(), sql)
    const update = (fn: (t: Turn) => Turn) => setTurns((ts) => ts.map((t) => (t.id === turn.id ? fn(t) : t)))
    setTurns((ts) => [...ts, turn])
    setBusy(true)
    const ctrl = new AbortController()
    abortRef.current = ctrl
    try {
      await askStream(turn.question, sql, history, (name, data, seq) => {
        if (isKnownEvent(name)) update((t) => applyEvent(t, toEvent(name, data as never, seq)))
      }, ctrl.signal)
    } catch (e) {
      const err = e as Error
      const error = err.name === 'AbortError'
        ? { code: 'stopped', message: 'Stopped. Ask again or edit the question.', retryable: true }
        : e instanceof ApiFailure ? { code: e.code, message: e.message, retryable: e.retryable }
        : { code: 'network', message: err.message, retryable: true }
      update((t) => (t.done ? t : { ...t, error }))
    } finally {
      update(finalize)
      setBusy(false)
      abortRef.current = null
    }
  }, [busy])

  const stop = useCallback(() => abortRef.current?.abort(), [])
  const retry = useCallback((turn: Turn) => ask(turn.question, turn.editedSql), [ask])
  const clear = useCallback(() => {
    abortRef.current?.abort()
    setTurns([])
  }, [])

  return { turns, busy, ask, stop, retry, clear }
}
