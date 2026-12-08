import type { Cell } from '../types/api'

const slug = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 60) || 'result'

function download(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob)
  const a = Object.assign(document.createElement('a'), { href: url, download: name })
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

const csvCell = (v: Cell) => {
  const s = v === null ? '' : String(v)
  return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s
}

export function exportCsv(title: string, columns: string[], rows: Cell[][]) {
  const text = [columns, ...rows].map((r) => r.map(csvCell).join(',')).join('\n')
  download(new Blob([text], { type: 'text/csv;charset=utf-8' }), `${slug(title)}.csv`)
}

/** A standalone copy of the chart SVG with a white background and its title. */
function standaloneSvg(svg: SVGSVGElement, title: string): { markup: string; width: number; height: number } {
  const { width, height } = svg.getBoundingClientRect()
  const pad = 36
  const clone = svg.cloneNode(true) as SVGSVGElement
  const ns = 'http://www.w3.org/2000/svg'
  const root = document.createElementNS(ns, 'svg')
  root.setAttribute('xmlns', ns)
  root.setAttribute('width', String(width))
  root.setAttribute('height', String(height + pad))
  root.setAttribute('viewBox', `0 0 ${width} ${height + pad}`)
  root.setAttribute('font-family', 'system-ui, -apple-system, Segoe UI, Roboto, sans-serif')
  const bg = document.createElementNS(ns, 'rect')
  bg.setAttribute('width', '100%')
  bg.setAttribute('height', '100%')
  bg.setAttribute('fill', '#ffffff')
  const text = document.createElementNS(ns, 'text')
  text.setAttribute('x', '12')
  text.setAttribute('y', '22')
  text.setAttribute('font-size', '14')
  text.setAttribute('font-weight', '600')
  text.setAttribute('fill', '#18181b')
  text.textContent = title
  const g = document.createElementNS(ns, 'g')
  g.setAttribute('transform', `translate(0, ${pad})`)
  clone.removeAttribute('class')
  g.appendChild(clone)
  root.append(bg, text, g)
  return { markup: new XMLSerializer().serializeToString(root), width, height: height + pad }
}

export function exportSvg(svg: SVGSVGElement, title: string) {
  download(new Blob([standaloneSvg(svg, title).markup], { type: 'image/svg+xml' }), `${slug(title)}.svg`)
}

export async function exportPng(svg: SVGSVGElement, title: string, scale = 2): Promise<void> {
  const { markup, width, height } = standaloneSvg(svg, title)
  const url = URL.createObjectURL(new Blob([markup], { type: 'image/svg+xml' }))
  try {
    const img = new Image()
    await new Promise<void>((resolve, reject) => {
      img.onload = () => resolve()
      img.onerror = () => reject(new Error('Could not render the chart image'))
      img.src = url
    })
    const canvas = Object.assign(document.createElement('canvas'), { width: width * scale, height: height * scale })
    const ctx = canvas.getContext('2d')!
    ctx.scale(scale, scale)
    ctx.drawImage(img, 0, 0)
    const blob = await new Promise<Blob | null>((r) => canvas.toBlob(r, 'image/png'))
    if (!blob) throw new Error('Could not create the PNG')
    download(blob, `${slug(title)}.png`)
  } finally {
    URL.revokeObjectURL(url)
  }
}

/** Tab-separated, so it pastes into spreadsheets as cells. */
export const toTsv = (columns: string[], rows: Cell[][]) =>
  [columns, ...rows].map((r) => r.map((v) => (v === null ? '' : String(v))).join('\t')).join('\n')
