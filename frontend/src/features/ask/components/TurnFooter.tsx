import Icon from '../../../components/ui/Icon'
import { useToast } from '../../../components/ui/toastContext'
import { copyText } from '../../../lib/clipboard'
import type { DoneEvent } from '../../../types/events'
import { STOP_NOTES } from '../constants'

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`

/** Answer actions and provenance: copy, latency, model calls, tokens, queries, early stop. */
export default function TurnFooter({ done, runId, answer }: { done: DoneEvent; runId?: string; answer: string }) {
  const toast = useToast()
  const parts = [
    `${(done.latency_ms / 1000).toFixed(1)}s`,
    done.llm_calls ? plural(done.llm_calls, 'model call', 'model calls') : 'instant',
    done.llm_calls ? `${(done.prompt_tokens + done.completion_tokens).toLocaleString('en-US')} tokens` : null,
    done.steps ? plural(done.steps, 'query', 'queries') : null,
    done.steps ? (STOP_NOTES[done.stop_reason] ?? null) : null, // every note refers to a shown result
  ]
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-zinc-400">
      {answer && (
        <button type="button" onClick={() => copyText(answer).then(() => toast('Answer copied'), () => toast('Copy failed', 'error'))}
                className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-zinc-500 transition hover:bg-zinc-100 hover:text-zinc-800">
          <Icon name="copy" className="size-3.5" />Copy
        </button>
      )}
      <p title={runId ? `run ${runId}` : undefined}>{parts.filter(Boolean).join(' · ')}</p>
    </div>
  )
}
