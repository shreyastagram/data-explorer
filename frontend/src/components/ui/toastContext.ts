import { createContext, useContext } from 'react'

export type Tone = 'success' | 'error' | 'info'
export const ToastContext = createContext<(text: string, tone?: Tone) => void>(() => {})
/** Show a short feedback message: toast('SQL copied'), toast('Export failed', 'error'). */
export const useToast = () => useContext(ToastContext)
