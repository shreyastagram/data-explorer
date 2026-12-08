import { useCallback, useState, type ReactNode } from 'react'
import Icon from './Icon'
import { ToastContext, type Tone } from './toastContext'

interface Toast { id: number; text: string; tone: Tone }

/** Short-lived feedback messages (copied, exported, failed), announced politely to screen readers. */
export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([])
  const notify = useCallback((text: string, tone: Tone = 'success') => {
    const id = Date.now() + Math.random()
    setToasts((t) => [...t.slice(-2), { id, text, tone }])
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 2600)
  }, [])
  return (
    <ToastContext.Provider value={notify}>
      {children}
      <div className="pointer-events-none fixed inset-x-0 top-3 z-50 flex flex-col items-center gap-2 px-3" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id}
               className="pointer-events-auto flex items-center gap-2 rounded-full bg-zinc-900/95 px-4 py-2 text-sm text-white shadow-lg ring-1 ring-white/10 backdrop-blur">
            <Icon name={t.tone === 'error' ? 'alert' : t.tone === 'info' ? 'info' : 'check'}
                  className={`size-4 ${t.tone === 'error' ? 'text-rose-400' : t.tone === 'info' ? 'text-sky-300' : 'text-emerald-400'}`} />
            {t.text}
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  )
}
