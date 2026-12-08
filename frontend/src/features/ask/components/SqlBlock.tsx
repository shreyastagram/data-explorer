import { useState } from 'react'
import Icon from '../../../components/ui/Icon'
import { useToast } from '../../../components/ui/toastContext'
import { copyText } from '../../../lib/clipboard'

interface Props {
  sql: string
  onRun?: (sql: string) => void
  disabled?: boolean
}

/** The SQL behind an answer: copy, or edit and re-run (still goes through the guardrails). */
export default function SqlBlock({ sql, onRun, disabled }: Props) {
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState(sql)
  const toast = useToast()
  const btn = 'inline-flex items-center gap-1 rounded-md px-2 py-1 text-zinc-400 transition hover:bg-white/10 hover:text-white'
  return (
    <div className="overflow-hidden rounded-xl bg-zinc-950 text-zinc-100 ring-1 ring-zinc-800">
      <div className="flex items-center justify-between border-b border-zinc-800 px-3 py-1.5 text-[11px]">
        <span className="inline-flex items-center gap-1.5 font-medium text-zinc-400"><Icon name="code" className="size-3.5" />SQL · read-only</span>
        <div className="flex gap-1">
          <button type="button" className={btn}
                  onClick={() => copyText(sql).then(() => toast('SQL copied'), () => toast('Copy failed', 'error'))}>
            <Icon name="copy" className="size-3.5" />Copy
          </button>
          {onRun && (
            <button type="button" className={btn} onClick={() => { setDraft(sql); setEditing(!editing) }}>
              <Icon name={editing ? 'close' : 'edit'} className="size-3.5" />{editing ? 'Cancel' : 'Edit'}
            </button>
          )}
        </div>
      </div>
      {editing ? (
        <div className="p-2">
          <textarea value={draft} onChange={(e) => setDraft(e.target.value)} rows={6} spellCheck={false} aria-label="Edit SQL"
                    className="w-full rounded-lg bg-zinc-900 p-3 font-mono text-xs leading-relaxed outline-none ring-1 ring-zinc-700 focus:ring-indigo-500" />
          <button type="button" disabled={disabled || !draft.trim()}
                  onClick={() => { onRun?.(draft); setEditing(false) }}
                  className="mt-2 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-indigo-500 disabled:opacity-50">
            Run edited SQL
          </button>
        </div>
      ) : (
        <pre className="overflow-x-auto whitespace-pre-wrap p-3 font-mono text-xs leading-relaxed">{sql}</pre>
      )}
    </div>
  )
}
