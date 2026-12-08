import { Fragment, type ReactNode } from 'react'

/** Inline **bold** and `code`; everything else is plain text (no HTML is ever injected). */
function inline(text: string): ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((part, i) => {
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4)
      return <strong key={i} className="font-semibold text-zinc-900">{part.slice(2, -2)}</strong>
    if (part.startsWith('`') && part.endsWith('`') && part.length > 2)
      return <code key={i} className="rounded bg-zinc-100 px-1 font-mono text-[0.85em]">{part.slice(1, -1)}</code>
    return <Fragment key={i}>{part}</Fragment>
  })
}

/** Minimal Markdown for model answers: paragraphs, "-"/"*" and "1." lists, **bold**, `code`. */
export default function Markdown({ text, trailing }: { text: string; trailing?: ReactNode }) {
  const blocks: ReactNode[] = []
  let list: { ordered: boolean; items: string[] } | null = null
  const flush = () => {
    if (!list) return
    const items = list.items.map((it, i) => <li key={i}>{inline(it)}</li>)
    blocks.push(list.ordered
      ? <ol key={blocks.length} className="list-decimal space-y-0.5 pl-5">{items}</ol>
      : <ul key={blocks.length} className="list-disc space-y-0.5 pl-5">{items}</ul>)
    list = null
  }
  for (const raw of text.split('\n')) {
    const line = raw.trim()
    const bullet = /^[-*•]\s+(.*)$/.exec(line)
    const numbered = /^\d+[.)]\s+(.*)$/.exec(line)
    if (bullet || numbered) {
      const ordered = !!numbered
      if (list && list.ordered !== ordered) flush()
      list ??= { ordered, items: [] }
      list.items.push((bullet ?? numbered)![1])
    } else {
      flush()
      if (line) blocks.push(<p key={blocks.length}>{inline(line)}</p>)
    }
  }
  flush()
  return (
    <div className="space-y-2 text-[15px] leading-relaxed text-zinc-800">
      {blocks}
      {trailing}
    </div>
  )
}
