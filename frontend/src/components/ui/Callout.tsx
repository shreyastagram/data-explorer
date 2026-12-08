import type { ReactNode } from 'react'
import Icon from './Icon'

const TONES = {
  warning: { box: 'bg-amber-50 ring-amber-200 text-amber-900', icon: 'text-amber-500' },
  error: { box: 'bg-rose-50 ring-rose-200 text-rose-900', icon: 'text-rose-500' },
  info: { box: 'bg-indigo-50 ring-indigo-200 text-indigo-900', icon: 'text-indigo-500' },
} as const

interface Props {
  tone: keyof typeof TONES
  title: string
  children?: ReactNode
}

/** Message box for errors and notices. Errors are announced as alerts. */
export default function Callout({ tone, title, children }: Props) {
  const t = TONES[tone]
  return (
    <div className={`flex gap-3 rounded-xl p-3.5 text-sm ring-1 ${t.box}`} role={tone === 'error' ? 'alert' : undefined}>
      <Icon name={tone === 'info' ? 'info' : 'alert'} className={`mt-0.5 size-4 shrink-0 ${t.icon}`} />
      <div className="min-w-0 flex-1">
        <p className="font-semibold">{title}</p>
        {children}
      </div>
    </div>
  )
}
