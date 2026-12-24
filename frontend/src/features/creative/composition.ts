export type Style = 'editorial' | 'impact'
export type Format = 1080 | 1350
export type Artwork = {
  title: string
  message: string
  cta: string
  brand: string
  logo: HTMLImageElement | null
}
export type Design = {
  background: string
  titleColor: string
  messageColor: string
  ctaColor: string
  font: 'Arial' | 'Georgia' | 'Trebuchet MS'
  fontScale: number
  alignment: 'left' | 'center'
  textX: number
  textY: number
  ctaX: number
  ctaY: number
  photoZoom: number
  photoX: number
  photoY: number
  logoScale: number
  logoX: number
  logoY: number
  showBrand: boolean
}
type Context = CanvasRenderingContext2D
type Box = [number, number, number, number]

export const DEFAULT_DESIGN: Design = {
  background: '#fcf7ed', titleColor: '#143c35', messageColor: '#143c35', ctaColor: '#ad653b',
  font: 'Arial', fontScale: 100, alignment: 'center', textX: 0, textY: 0, ctaX: 0, ctaY: 0,
  photoZoom: 100, photoX: 0, photoY: 0, logoScale: 100, logoX: 0, logoY: 0, showBrand: true,
}

export const PALETTES = {
  'Atelier': { background: '#fcf7ed', titleColor: '#143c35', messageColor: '#143c35', ctaColor: '#ad653b' },
  'Bleu nuit': { background: '#eef3f8', titleColor: '#12304a', messageColor: '#243d52', ctaColor: '#197c91' },
  'Terracotta': { background: '#fbefe9', titleColor: '#633726', messageColor: '#633726', ctaColor: '#b94b32' },
  'Impact': { background: '#101c32', titleColor: '#fffdf7', messageColor: '#fffdf7', ctaColor: '#d3ff6a' },
} as const

export function paletteFromNotes(notes: string): Partial<Design> {
  const words = notes.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLocaleLowerCase()
  if (/\b(?:bleu|blue|azur|navy|marine)\b/.test(words)) return PALETTES['Bleu nuit']
  if (/\b(?:terracotta|terre cuite|rouge|red|corail|coral)\b/.test(words)) return PALETTES.Terracotta
  if (/\b(?:impact|noir|black|lime|fluo)\b/.test(words)) return PALETTES.Impact
  return PALETTES.Atelier
}

export async function readLogo(file: File) {
  if (file.size > 2 * 1024 * 1024) throw new Error('Invalid logo')
  const header = new Uint8Array(await file.slice(0, 8).arrayBuffer())
  const png = [137, 80, 78, 71, 13, 10, 26, 10].every((n, i) => n === header[i])
  const jpeg = header[0] === 255 && header[1] === 216 && header[2] === 255
  if (!png && !jpeg) throw new Error('Invalid logo')
  const bitmap = await createImageBitmap(file)
  try {
    if (bitmap.width > 4096 || bitmap.height > 4096) throw new Error('Invalid logo')
    const canvas = document.createElement('canvas')
    const scale = Math.min(1, 512 / Math.max(bitmap.width, bitmap.height))
    canvas.width = Math.max(1, Math.round(bitmap.width * scale))
    canvas.height = Math.max(1, Math.round(bitmap.height * scale))
    canvas.getContext('2d')!.drawImage(bitmap, 0, 0, canvas.width, canvas.height)
    const logo = new Image()
    logo.src = canvas.toDataURL('image/png')
    await logo.decode()
    return logo
  } finally { bitmap.close() }
}

function block(ctx: Context, color: string, [x, y, w, h]: Box, radius = 0) {
  ctx.fillStyle = color
  ctx.beginPath()
  ctx.roundRect(x, y, w, h, radius)
  ctx.fill()
}

function lettering(ctx: Context, value: string, [x, y, width, height]: Box, color: string,
  max: number, min: number, weight: number, align: 'center' | 'left', design: Design,
  serif = false, offsetX = 0, offsetY = 0) {
  const font = serif ? 'Georgia' : design.font
  for (let size = Math.round(max * design.fontScale / 100); size >= Math.round(min * design.fontScale / 100); size -= 2) {
    ctx.font = `${weight} ${size}px "${font}"`
    const lines: string[] = []
    const leading = Math.ceil(size * 1.18)
    for (const paragraph of value.split('\n')) {
      let line = ''
      for (const word of paragraph.split(/[ \t]+/u)) {
        const next = line ? line + ' ' + word : word
        if (line && ctx.measureText(next).width > width) {
          lines.push(line)
          line = word
        } else line = next
      }
      lines.push(line)
    }
    if (leading * lines.length > height || lines.some(line => ctx.measureText(line).width > width)) continue
    ctx.textBaseline = 'middle'
    ctx.textAlign = align
    ctx.fillStyle = color
    const first = y + offsetY + (height - (lines.length - 1) * leading) / 2
    lines.forEach((line, i) => ctx.fillText(line, (align === 'center' ? x + width / 2 : x) + offsetX, first + i * leading))
    return
  }
  throw new Error('Shorten the copy or reduce the text size. No text will be cropped.')
}

function photograph(ctx: Context, photo: HTMLImageElement, [x, y, w, h]: Box, whole: boolean, design: Design) {
  const fit = whole ? Math.min : Math.max
  const scale = fit(w / photo.naturalWidth, h / photo.naturalHeight) * design.photoZoom / 100
  const dw = photo.naturalWidth * scale, dh = photo.naturalHeight * scale
  const dx = x + (w - dw) / 2 + design.photoX / 100 * w
  const dy = y + (h - dh) / 2 + design.photoY / 100 * h
  ctx.save()
  ctx.beginPath()
  ctx.rect(x, y, w, h)
  ctx.clip()
  ctx.drawImage(photo, dx, dy, dw, dh)
  ctx.restore()
}

function draw(ctx: Context, art: Artwork, design: Design, style: Style, h: Format,
  photo?: HTMLImageElement, whole = false) {
  const { logo, brand } = art
  const dark = style === 'impact'
  const accent = design.ctaColor
  block(ctx, design.background, [0, 0, 1080, h])
  if (logo && photo) {
    const scale = 82 / Math.max(logo.width, logo.height) * design.logoScale / 100
    const w = logo.width * scale, height = logo.height * scale
    const x = (dark ? 62 : 100) + design.logoX
    const y = (dark ? h - 478 : 62) + design.logoY
    block(ctx, '#ffffff', [x - 48, y - 48, 96, 96], 18)
    ctx.drawImage(logo, x - w / 2, y - height / 2, w, height)
  }
  if (design.showBrand) {
    ctx.save()
    if (dark) {
      ctx.translate(0, h - 400)
      ctx.rotate(-Math.PI / 2)
    }
    const span = dark ? h - 400 : 1080
    const start = logo ? (dark ? 142 : 164) : 56
    lettering(ctx, brand, [start, 12, span - start - (dark ? 56 : start), 100],
      dark ? accent : design.titleColor, 42, 26, 700, 'center', design)
    ctx.restore()
  }

  const align = design.alignment
  if (dark) {
    const panel = h - 400
    if (photo) photograph(ctx, photo, [124, 0, 956, panel], whole, design)
    block(ctx, accent, [0, panel, 1080, 9])
    lettering(ctx, art.title, [54, panel + 30, 972, 136], design.titleColor, 100, 36, 800, align, design, false, design.textX, design.textY)
    block(ctx, design.messageColor + '55', [54, panel + 180, 972, 2])
    lettering(ctx, art.message, [54, panel + 194, 602, 178], design.messageColor, 38, 24, 400, align, design, false, design.textX, design.textY)
    const cx = 686 + design.ctaX, cy = panel + 225 + design.ctaY
    block(ctx, accent, [cx, cy, 340, 116], 22)
    lettering(ctx, art.cta, [cx + 20, cy + 10, 300, 96], design.background, 38, 24, 700, 'center', design)
  } else {
    const panel = h - 424
    if (photo) photograph(ctx, photo, [52, 124, 976, panel - 124], whole, design)
    block(ctx, accent, [52, panel, 976, 5])
    lettering(ctx, art.title, [58, panel + 24, 964, 126], design.titleColor, 96, 36, 700, align, design, true, design.textX, design.textY)
    lettering(ctx, art.message, [70, panel + 152, 940, 132], design.messageColor, 40, 24, 400, align, design, false, design.textX, design.textY)
    const cx = 220 + design.ctaX, cy = h - 124 + design.ctaY
    block(ctx, design.ctaColor, [cx, cy, 640, 90], 45)
    lettering(ctx, art.cta, [cx + 34, cy + 5, 572, 80], design.background, 38, 24, 700, 'center', design)
  }
}

export function layoutIssue(art: Artwork, design: Design): string {
  if (![art.title, art.message, art.cta].every(value => value.trim()) ||
      art.title.length > 120 || art.message.length > 550 || art.cta.length > 100) {
    return 'Enter a title, message and CTA within the text limits.'
  }
  const ctx = document.createElement('canvas').getContext('2d')
  if (!ctx) return 'Cannot render the artwork.'
  try {
    for (const style of ['editorial', 'impact'] as const) draw(ctx, art, design, style, 1080)
    return ''
  } catch (err) {
    return err instanceof Error ? err.message : 'Cannot render the artwork.'
  }
}

export async function compose(art: Artwork, design: Design, photo: HTMLImageElement,
  style: Style, height: Format, whole: boolean) {
  const canvas = document.createElement('canvas')
  canvas.width = 1080
  canvas.height = height
  const ctx = canvas.getContext('2d')
  if (!ctx) throw new Error('Canvas unavailable')
  ctx.imageSmoothingQuality = 'high'
  draw(ctx, art, design, style, height, photo, whole)
  return new Promise<Blob>((resolve, reject) =>
    canvas.toBlob(blob => blob ? resolve(blob) : reject(new Error('PNG unavailable')), 'image/png'))
}
