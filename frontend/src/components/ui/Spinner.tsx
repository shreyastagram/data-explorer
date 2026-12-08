/** Inline loading indicator with a label (announced to screen readers). */
export default function Spinner({ label }: { label: string }) {
  return (
    <p className="flex items-center gap-2 text-sm text-zinc-500" role="status">
      <span className="size-3.5 animate-spin rounded-full border-2 border-zinc-300 border-t-indigo-600" aria-hidden />
      {label}
    </p>
  )
}
