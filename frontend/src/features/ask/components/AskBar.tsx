import { useEffect, useRef, useState } from 'react'
import Icon from '../../../components/ui/Icon'
import { MAX_QUESTION_LENGTH } from '../constants'

interface Props {
  busy: boolean
  onAsk: (question: string) => void
  onStop: () => void
}

/** Message composer: grows with the text, Enter sends, Shift+Enter adds a line, Stop while streaming. */
export default function AskBar({ busy, onAsk, onStop }: Props) {
  const [input, setInput] = useState('')
  const ref = useRef<HTMLTextAreaElement>(null)
  useEffect(() => {
    if (!busy && window.matchMedia('(pointer: fine)').matches) ref.current?.focus()
  }, [busy])
  useEffect(() => {
    const el = ref.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`
  }, [input])
  const send = () => {
    if (!input.trim() || busy) return
    onAsk(input)
    setInput('')
  }
  const near = input.length > MAX_QUESTION_LENGTH * 0.8
  return (
    <form onSubmit={(e) => { e.preventDefault(); send() }}
          className="flex items-end gap-2 rounded-2xl bg-white p-2 shadow-lg shadow-zinc-900/5 ring-1 ring-zinc-200 transition focus-within:ring-2 focus-within:ring-indigo-500/60">
      <textarea ref={ref} value={input} rows={1} maxLength={MAX_QUESTION_LENGTH} aria-label="Message"
                placeholder="Ask anything about NYC taxi trips…"
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send() } }}
                className="max-h-40 min-h-10 flex-1 resize-none bg-transparent px-2 py-2 text-[15px] text-zinc-900 outline-none placeholder:text-zinc-400" />
      {near && <span className="self-center text-[11px] tabular-nums text-zinc-400">{input.length}/{MAX_QUESTION_LENGTH}</span>}
      {busy ? (
        <button type="button" onClick={onStop} aria-label="Stop"
                className="grid size-10 shrink-0 place-items-center rounded-xl bg-zinc-900 text-white transition hover:bg-zinc-700">
          <Icon name="stop" className="size-4" />
        </button>
      ) : (
        <button type="submit" disabled={!input.trim()} aria-label="Send"
                className="grid size-10 shrink-0 place-items-center rounded-xl bg-gradient-to-br from-indigo-600 to-violet-600 text-white shadow-sm transition hover:brightness-110 disabled:from-zinc-200 disabled:to-zinc-200 disabled:text-zinc-400 disabled:shadow-none">
          <Icon name="send" className="size-4" />
        </button>
      )}
    </form>
  )
}
