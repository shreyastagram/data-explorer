export type SseHandler = (event: string, data: unknown, id: number) => void

/** A failed request, with the backend's error code when it sent one (e.g. 429 busy). */
export class ApiFailure extends Error {
  code: string
  retryable: boolean
  constructor(code: string, message: string, retryable = false) {
    super(message)
    this.code = code
    this.retryable = retryable
  }
}

/** POST JSON and parse a Server-Sent Events response (EventSource can't POST). Comments (pings) are skipped. */
export async function postSse(url: string, body: unknown, onEvent: SseHandler, signal: AbortSignal): Promise<void> {
  let res: Response
  try {
    res = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
      body: JSON.stringify(body),
      signal,
    })
  } catch (e) {
    if ((e as Error).name === 'AbortError') throw e
    throw new ApiFailure('network', 'Could not reach the server. Check your connection and try again.', true)
  }
  if (!res.ok || !res.body) {
    const detail = await res.json().catch(() => null)
    throw new ApiFailure(detail?.code ?? 'network', detail?.message ?? `Request failed (${res.status}).`,
                         detail?.retryable ?? res.status >= 500)
  }
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += value.replace(/\r\n/g, '\n')
    let sep: number
    while ((sep = buffer.indexOf('\n\n')) >= 0) {
      const block = buffer.slice(0, sep)
      buffer = buffer.slice(sep + 2)
      let event = 'message'
      let id = 0
      const data: string[] = []
      for (const line of block.split('\n')) {
        if (line.startsWith('event:')) event = line.slice(6).trim()
        else if (line.startsWith('data:')) data.push(line.slice(5).trimStart())
        else if (line.startsWith('id:')) id = Number(line.slice(3).trim()) || 0
      }
      if (data.length) onEvent(event, JSON.parse(data.join('\n')), id)
    }
  }
}

export async function getJson<T>(url: string): Promise<T> {
  const res = await fetch(url)
  if (!res.ok) throw new Error(`${url} ${res.status}`)
  return res.json()
}
