import { useEffect, useState } from 'react'
import { fetchAbout } from '../../api'
import type { About } from '../../types/api'
import { FALLBACK_EXAMPLES } from './constants'

/** What the assistant can explore (/api/about); falls back to built-in examples if the backend is down. */
export function useAbout() {
  const [about, setAbout] = useState<About | null>(null)
  useEffect(() => {
    fetchAbout().then(setAbout).catch(() => setAbout(null))
  }, [])
  return { about, examples: about?.examples ?? FALLBACK_EXAMPLES }
}
