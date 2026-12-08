import { fmtCell } from '../../lib/format'
import type { Cell } from '../../types/api'
import { MAX_VISIBLE_ROWS } from './chartTheme'

interface Props {
  columns: string[]
  rows: Cell[][]
  total?: number
  compact?: boolean
}

const numeric = (v: Cell) => typeof v === 'number'

/** Scrollable result table with a sticky header; numbers right-aligned. `compact` for step previews. */
export default function ResultTable({ columns, rows, total = rows.length, compact }: Props) {
  const cell = compact ? 'px-2.5 py-1' : 'px-3.5 py-2'
  const shown = rows.slice(0, MAX_VISIBLE_ROWS)
  const right = columns.map((_, j) => shown.length > 0 && shown.every((r) => r[j] === null || numeric(r[j])))
  return (
    <div className={`${compact ? 'max-h-44' : 'max-h-80'} overflow-auto rounded-xl ring-1 ring-zinc-200`}>
      <table className="w-full text-left text-xs">
        <thead className="sticky top-0 z-10 bg-zinc-50/95 text-zinc-500 backdrop-blur">
          <tr>
            {columns.map((c, j) => (
              <th key={c} className={`${cell} whitespace-nowrap font-medium ${right[j] ? 'text-right' : ''}`}>{c.replace(/_/g, ' ')}</th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-zinc-100 bg-white tabular-nums text-zinc-800">
          {shown.map((r, i) => (
            <tr key={i} className="hover:bg-indigo-50/40">
              {r.map((v, j) => <td key={j} className={`whitespace-nowrap ${cell} ${right[j] ? 'text-right' : ''}`}>{fmtCell(v)}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
      {total > shown.length && (
        <p className="sticky bottom-0 bg-zinc-50/95 px-3 py-1.5 text-xs text-zinc-500">
          Showing {shown.length.toLocaleString('en-US')} of {total.toLocaleString('en-US')} rows
        </p>
      )}
    </div>
  )
}
