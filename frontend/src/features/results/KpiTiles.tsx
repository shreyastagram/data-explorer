import { fmtCell } from '../../lib/format'
import type { QueryResult } from '../../types/api'

/** A single-row answer shown as headline numbers instead of a one-row table. */
export default function KpiTiles({ result }: { result: QueryResult }) {
  const row = result.rows[0]
  const labels = result.columns.map((c, i) => [c, row[i]] as const).filter(([, v]) => typeof v !== 'number')
  const values = result.columns.map((c, i) => [c, row[i]] as const).filter(([, v]) => typeof v === 'number')
  return (
    <div className="space-y-2">
      {labels.length > 0 && <p className="text-sm font-medium text-zinc-600">{labels.map(([, v]) => fmtCell(v)).join(' · ')}</p>}
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        {values.map(([c, v]) => (
          <div key={c} className="rounded-xl bg-gradient-to-br from-indigo-50 to-white px-4 py-3 ring-1 ring-indigo-100">
            <p className="text-xs font-medium capitalize text-zinc-500">{c.replace(/_/g, ' ')}</p>
            <p className="mt-0.5 text-2xl font-semibold tracking-tight tabular-nums text-zinc-900 sm:text-3xl">{fmtCell(v)}</p>
          </div>
        ))}
      </div>
    </div>
  )
}
