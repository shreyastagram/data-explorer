import { useEffect, useRef, useState } from 'react'
import Icon from '../components/ui/Icon'
import AskBar from '../features/ask/components/AskBar'
import TurnView from '../features/ask/components/TurnView'
import WelcomeCard from '../features/ask/components/WelcomeCard'
import { useAbout } from '../features/ask/useAbout'
import { useAsk } from '../features/ask/useAsk'
import { StatsPanel, StatsStrip } from '../features/stats/LiveStats'

function Brand() {
  return (
    <div className="flex items-center gap-2.5">
      <span className="grid size-8 place-items-center rounded-xl bg-gradient-to-br from-indigo-500 to-violet-600 text-white shadow-sm shadow-indigo-500/30">
        <Icon name="chart" className="size-4" />
      </span>
      <div className="leading-tight">
        <p className="text-sm font-semibold tracking-tight text-zinc-900">Data Explorer</p>
        <p className="text-[11px] text-zinc-500">NYC taxi · Jan 2026</p>
      </div>
    </div>
  )
}

/** Page layout: sidebar (desktop) or top bar + stats strip (mobile), conversation, composer. */
export default function App() {
  const { turns, busy, ask, stop, retry, clear } = useAsk()
  const { about, examples } = useAbout()
  const [showStats, setShowStats] = useState(false)
  const bottomRef = useRef<HTMLDivElement>(null)
  const lastTurn = turns[turns.length - 1]

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [turns.length, lastTurn?.answer, lastTurn?.result, lastTurn?.timeline.length])

  const newChat = (
    <button type="button" onClick={clear} disabled={busy || !turns.length}
            className="inline-flex items-center gap-1.5 rounded-xl bg-white px-3 py-2 text-xs font-medium text-zinc-700 shadow-sm ring-1 ring-zinc-200 transition hover:bg-zinc-50 disabled:opacity-50">
      <Icon name="plus" className="size-3.5" />New chat
    </button>
  )

  return (
    <div className="flex h-dvh bg-zinc-50 text-zinc-900 antialiased">
      <aside className="hidden w-72 shrink-0 flex-col gap-6 border-r border-zinc-200/80 bg-zinc-50/80 p-4 lg:flex">
        <Brand />
        {newChat}
        <StatsPanel />
        <section className="space-y-1.5">
          <h2 className="px-1 text-[11px] font-semibold uppercase tracking-wider text-zinc-400">Try asking</h2>
          {examples.slice(0, 4).map((q) => (
            <button key={q} type="button" disabled={busy} onClick={() => ask(q)}
                    className="block w-full rounded-lg px-2 py-1.5 text-left text-xs text-zinc-600 transition hover:bg-white hover:text-zinc-900 hover:shadow-sm disabled:opacity-50">
              {q}
            </button>
          ))}
        </section>
        {about && <p className="mt-auto px-1 text-[11px] text-zinc-400">Model: {about.model.name}</p>}
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-10 border-b border-zinc-200/80 bg-zinc-50/85 backdrop-blur lg:hidden">
          <div className="flex items-center justify-between px-4 py-2.5">
            <Brand />
            <div className="flex items-center gap-2">
              <button type="button" onClick={() => setShowStats(!showStats)} aria-expanded={showStats} aria-label="Live stats"
                      className={`grid size-9 place-items-center rounded-xl ring-1 ring-zinc-200 transition ${showStats ? 'bg-indigo-50 text-indigo-700' : 'bg-white text-zinc-600'}`}>
                <Icon name="activity" className="size-4" />
              </button>
              {turns.length > 0 && (
                <button type="button" onClick={clear} disabled={busy} aria-label="New chat"
                        className="grid size-9 place-items-center rounded-xl bg-white text-zinc-600 ring-1 ring-zinc-200 disabled:opacity-50">
                  <Icon name="plus" className="size-4" />
                </button>
              )}
            </div>
          </div>
          {showStats && <StatsStrip />}
        </header>

        <main className="flex-1 overflow-y-auto">
          <div className="mx-auto w-full max-w-3xl space-y-8 px-4 py-6 sm:px-6 sm:py-8">
            {turns.length === 0 && <WelcomeCard about={about} examples={examples} onPick={(q) => ask(q)} />}
            {turns.map((t, i) => (
              <TurnView key={t.id} turn={t} busy={busy} isLast={i === turns.length - 1}
                        onRunSql={(q, sql) => ask(q, sql)} onRetry={retry} />
            ))}
            <div ref={bottomRef} />
          </div>
        </main>

        <footer className="bg-gradient-to-t from-zinc-50 via-zinc-50 to-zinc-50/0 px-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] pt-2 sm:px-6">
          <div className="mx-auto max-w-3xl">
            <AskBar busy={busy} onAsk={(q) => ask(q)} onStop={stop} />
            <p className="mt-1.5 hidden text-center text-[11px] text-zinc-400 sm:block">
              Enter to send · Shift+Enter for a new line · answers come from read-only SQL you can inspect
            </p>
          </div>
        </footer>
      </div>
    </div>
  )
}
