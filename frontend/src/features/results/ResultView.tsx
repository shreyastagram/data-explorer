import { useRef, useState } from 'react'
import Icon from '../../components/ui/Icon'
import Menu from '../../components/ui/Menu'
import SegmentedControl from '../../components/ui/SegmentedControl'
import { useToast } from '../../components/ui/toastContext'
import { copyText } from '../../lib/clipboard'
import { exportCsv, exportPng, exportSvg, toTsv } from '../../lib/export'
import type { QueryResult } from '../../types/api'
import { isKpi } from './kpi'
import KpiTiles from './KpiTiles'
import ResultChart, { type ChartKind } from './ResultChart'
import ResultTable from './ResultTable'

type View = ChartKind | 'table'

/** A query result card: title, line/bar/table switch, export menu, empty and truncated states. */
export default function ResultView({ result }: { result: QueryResult }) {
  const chartable = result.chart.type !== 'table' && result.row_count > 1 && !!result.chart.x && result.chart.y.length > 0
  const [view, setView] = useState<View>(chartable ? (result.chart.type as ChartKind) : 'table')
  const chartRef = useRef<HTMLDivElement>(null)
  const toast = useToast()
  const title = result.chart.title || 'Result'

  if (result.row_count === 0) {
    return (
      <div className="flex items-center gap-3 rounded-xl border border-dashed border-zinc-300 p-4 text-sm text-zinc-600">
        <Icon name="database" className="size-5 text-zinc-400" />
        No rows matched. Try a broader question or another date range (data covers January 2026).
      </div>
    )
  }

  const svg = () => chartRef.current?.querySelector<SVGSVGElement>('svg.recharts-surface') ?? null
  const run = async (what: string, fn: () => void | Promise<void>) => {
    try {
      await fn()
      toast(`${what} ready`)
    } catch {
      toast(`Could not export ${what.toLowerCase()}`, 'error')
    }
  }
  const showChart = chartable && view !== 'table'
  const items = [
    ...(showChart ? [
      { label: 'Download PNG', hint: '.png', onSelect: () => run('PNG', () => exportPng(svg()!, title)) },
      { label: 'Download SVG', hint: '.svg', onSelect: () => run('SVG', () => exportSvg(svg()!, title)) },
    ] : []),
    { label: 'Download CSV', hint: '.csv', onSelect: () => run('CSV', () => exportCsv(title, result.columns, result.rows)) },
    { label: 'Copy data', hint: 'TSV', onSelect: () => copyText(toTsv(result.columns, result.rows))
        .then(() => toast('Data copied — paste into a spreadsheet'), () => toast('Copy failed', 'error')) },
  ]

  return (
    <section className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="min-w-0 text-[15px] font-semibold tracking-tight text-zinc-900">{title}</h3>
        <div className="flex items-center gap-1.5">
          {chartable && (
            <SegmentedControl value={view} onChange={setView} options={[
              { value: 'line', label: <Icon name="line" className="size-3.5" />, title: 'Line chart' },
              { value: 'bar', label: <Icon name="chart" className="size-3.5" />, title: 'Bar chart' },
              { value: 'table', label: <Icon name="table" className="size-3.5" />, title: 'Table' },
            ]} />
          )}
          <Menu label="Export" items={items} trigger={<><Icon name="download" className="size-3.5" />Export</>} />
        </div>
      </div>
      <div ref={chartRef}>
        {showChart ? <ResultChart result={result} kind={view as ChartKind} />
          : isKpi(result) ? <KpiTiles result={result} />
          : <ResultTable columns={result.columns} rows={result.rows} total={result.row_count} />}
      </div>
      {result.truncated && (
        <p className="text-xs text-zinc-500">Result capped at {result.row_count.toLocaleString('en-US')} rows.</p>
      )}
    </section>
  )
}
