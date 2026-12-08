import type { ReactNode } from 'react'

interface Props<T extends string> {
  options: readonly { value: T; label: ReactNode; title?: string }[]
  value: T
  onChange: (value: T) => void
}

/** Pill toggle between a few options (e.g. chart / table). */
export default function SegmentedControl<T extends string>({ options, value, onChange }: Props<T>) {
  return (
    <div className="inline-flex h-8 items-center rounded-lg bg-zinc-100 p-0.5 text-xs" role="group">
      {options.map((o) => (
        <button key={o.value} type="button" onClick={() => onChange(o.value)} aria-pressed={value === o.value}
                title={o.title}
                className={`inline-flex h-7 items-center gap-1 rounded-md px-2.5 font-medium transition ${
                  value === o.value ? 'bg-white text-zinc-900 shadow-sm' : 'text-zinc-500 hover:text-zinc-800'}`}>
          {o.label}
        </button>
      ))}
    </div>
  )
}
