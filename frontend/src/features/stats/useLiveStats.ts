import { useEffect, useState } from 'react'
import { fetchStats } from '../../api'
import type { Stats } from '../../types/api'

/** Polls /api/stats; `error` is true while the backend is unreachable. */
export function useLiveStats(intervalMs = 3000) {
  const [stats, setStats] = useState<Stats | null>(null)
  const [error, setError] = useState(false)

  useEffect(() => {
    let alive = true
    const load = () =>
      fetchStats()
        .then((s) => alive && (setStats(s), setError(false)))
        .catch(() => alive && setError(true))
    load()
    const id = setInterval(load, intervalMs)
    return () => {
      alive = false
      clearInterval(id)
    }
  }, [intervalMs])

  return { stats, error }
}
