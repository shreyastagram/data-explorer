import Icon from '../../../components/ui/Icon'
import type { About } from '../../../types/api'

interface Props {
  about: About | null
  examples: string[]
  onPick: (question: string) => void
}

const FEATURES = [
  { icon: 'sparkle', text: 'Plain English in, SQL out' },
  { icon: 'chart', text: 'Charts, tables and export' },
  { icon: 'activity', text: 'Live data, every step visible' },
] as const

/** Empty conversation: what this does, the data, and example questions to click. */
export default function WelcomeCard({ about, examples, onPick }: Props) {
  return (
    <section className="mx-auto max-w-2xl space-y-8 pt-4 sm:pt-12">
      <div className="space-y-3 text-center">
        <span className="inline-flex items-center gap-1.5 rounded-full bg-indigo-50 px-3 py-1 text-xs font-medium text-indigo-700 ring-1 ring-indigo-100">
          <span className="size-1.5 animate-pulse rounded-full bg-emerald-500" />Live NYC taxi data · January 2026
        </span>
        <h2 className="text-3xl font-semibold tracking-tight text-zinc-900 sm:text-4xl">
          Ask your data{' '}
          <span className="bg-gradient-to-r from-indigo-600 to-violet-600 bg-clip-text text-transparent">anything</span>
        </h2>
        <p className="mx-auto max-w-lg text-[15px] text-zinc-500">
          Type a question and get an answer with a chart in seconds. Every query is read-only and shown in full.
        </p>
        <div className="flex flex-wrap justify-center gap-2 pt-1">
          {FEATURES.map((f) => (
            <span key={f.text} className="inline-flex items-center gap-1.5 text-xs text-zinc-500">
              <Icon name={f.icon} className="size-3.5 text-indigo-500" />{f.text}
            </span>
          ))}
        </div>
      </div>
      <div className="grid gap-2.5 sm:grid-cols-2">
        {examples.map((q) => (
          <button key={q} type="button" onClick={() => onPick(q)}
                  className="group flex items-center justify-between gap-3 rounded-2xl bg-white p-4 text-left text-sm text-zinc-700 shadow-sm ring-1 ring-zinc-200 transition hover:-translate-y-0.5 hover:shadow-md hover:ring-indigo-300">
            {q}
            <Icon name="send" className="size-4 shrink-0 text-zinc-300 transition group-hover:translate-x-0.5 group-hover:text-indigo-500" />
          </button>
        ))}
      </div>
      {about && (
        <details className="group mx-auto max-w-xl text-xs text-zinc-600">
          <summary className="flex cursor-pointer list-none items-center justify-center gap-1.5 text-zinc-500 hover:text-zinc-800">
            <Icon name="database" className="size-3.5" />What data is available?
            <Icon name="chevron" className="size-3 transition group-open:rotate-90" />
          </summary>
          <ul className="mt-3 space-y-3 rounded-2xl bg-white p-4 ring-1 ring-zinc-200">
            {about.tables.map((t) => (
              <li key={t.name}>
                <span className="font-mono font-semibold text-zinc-900">{t.name}</span> — {t.description}
                <span className="mt-1 flex flex-wrap gap-1">
                  {t.columns.map((c) => <code key={c} className="rounded bg-zinc-100 px-1.5 py-0.5 text-[10px] text-zinc-600">{c}</code>)}
                </span>
              </li>
            ))}
            <li className="text-zinc-500">{about.limits}</li>
          </ul>
        </details>
      )}
    </section>
  )
}
