/** Inline stroke icons (24px grid), sized by the parent's font size via `size-*` classes. */
const PATHS = {
  send: 'M5 12h14M13 6l6 6-6 6',
  stop: 'M7 7h10v10H7z',
  plus: 'M12 5v14M5 12h14',
  download: 'M12 4v11m0 0l-4-4m4 4l4-4M5 19h14',
  copy: 'M9 9h10v10H9zM5 15V5h10',
  check: 'M5 12l4 4 10-10',
  chart: 'M4 19h16M7 16V10m5 6V6m5 10v-4',
  table: 'M4 6h16v12H4zM4 10h16M10 6v12',
  line: 'M4 17l5-5 4 3 7-8',
  chevron: 'M9 6l6 6-6 6',
  refresh: 'M4 11a8 8 0 0114-5l2 2M20 13a8 8 0 01-14 5l-2-2M18 4v4h-4M6 20v-4h4',
  alert: 'M12 8v5m0 3h.01M10.3 4.3L2.6 18a2 2 0 001.7 3h15.4a2 2 0 001.7-3L13.7 4.3a2 2 0 00-3.4 0z',
  info: 'M12 16v-5m0-3h.01M12 21a9 9 0 100-18 9 9 0 000 18z',
  sparkle: 'M12 3l1.8 4.9L19 9.7l-5.2 1.8L12 16.5l-1.8-5L5 9.7l5.2-1.8zM19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8z',
  database: 'M4 6c0-1.7 3.6-3 8-3s8 1.3 8 3-3.6 3-8 3-8-1.3-8-3zm0 0v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3',
  activity: 'M3 12h4l3-8 4 16 3-8h4',
  menu: 'M4 7h16M4 12h16M4 17h16',
  close: 'M6 6l12 12M18 6L6 18',
  code: 'M9 8l-4 4 4 4m6-8l4 4-4 4',
  edit: 'M4 20h4L19 9l-4-4L4 16zM13 7l4 4',
} as const

export type IconName = keyof typeof PATHS

export default function Icon({ name, className = 'size-4' }: { name: IconName; className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round"
         strokeLinejoin="round" className={className} aria-hidden>
      <path d={PATHS[name]} />
    </svg>
  )
}
