import { useEffect, useRef, useState, type ReactNode } from 'react'

interface Item { label: string; hint?: string; onSelect: () => void }

/** Small dropdown menu (closes on outside click and Escape). */
export default function Menu({ trigger, items, label }: { trigger: ReactNode; items: Item[]; label: string }) {
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === 'Escape' : !ref.current?.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', close)
    document.addEventListener('keydown', close)
    return () => {
      document.removeEventListener('mousedown', close)
      document.removeEventListener('keydown', close)
    }
  }, [open])
  return (
    <div ref={ref} className="relative">
      <button type="button" aria-haspopup="menu" aria-expanded={open} aria-label={label} onClick={() => setOpen(!open)}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-xs font-medium text-zinc-600 ring-1 ring-zinc-200 transition hover:bg-zinc-50 hover:text-zinc-900">
        {trigger}
      </button>
      {open && (
        <div role="menu"
             className="absolute right-0 z-20 mt-1.5 w-48 overflow-hidden rounded-xl bg-white p-1 shadow-xl ring-1 ring-zinc-200">
          {items.map((it) => (
            <button key={it.label} type="button" role="menuitem"
                    onClick={() => { setOpen(false); it.onSelect() }}
                    className="flex w-full items-center justify-between rounded-lg px-3 py-2 text-left text-sm text-zinc-700 hover:bg-zinc-100">
              {it.label}
              {it.hint && <span className="text-xs text-zinc-400">{it.hint}</span>}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
