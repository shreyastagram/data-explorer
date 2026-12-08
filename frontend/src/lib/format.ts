import type { Cell } from '../types/api'

const compact = new Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 1 })
const full = new Intl.NumberFormat('en-US', { maximumFractionDigits: 2 })
const ISO = /^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}(:\d{2})?)?$/

export const fmtCompact = (v: unknown) => (typeof v === 'number' ? compact.format(v) : String(v ?? ''))

export function fmtCell(v: Cell): string {
  if (v === null) return '—'
  if (typeof v === 'number') return full.format(v)
  if (typeof v === 'string' && ISO.test(v)) return v.replace('T00:00:00', '').replace('T', ' ')
  return String(v)
}

export const fmtLabel = (v: unknown) => (typeof v === 'string' ? fmtCell(v) : fmtCompact(v))
