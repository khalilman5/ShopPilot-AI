import { useEffect, useState } from 'react'
import { useLocale } from './i18n'
import { compose, DEFAULT_DESIGN, layoutIssue, PALETTES, paletteFromNotes, type Artwork, type Design, type Format, type Style } from './composition'

interface Props extends Artwork {
  photo: HTMLImageElement
  number: number
  styleNotes?: string
}

function Range({ label, value, min, max, step = 1, change }: {
  label: string; value: number; min: number; max: number; step?: number; change: (value: number) => void
}) {
  return <label className="design-range">{label}<input type="range" min={min} max={max} step={step}
    value={value} onChange={e => change(Number(e.target.value))} /><small>{value}</small></label>
}

function Export({ photo, brand, title, message, cta, logo, number, style, height, whole, design }: Props & {
  style: Style; height: Format; whole: boolean; design: Design
}) {
  const { t } = useLocale()
  const [url, setUrl] = useState('')
  const [failed, setFailed] = useState(false)
  const [verified, setVerified] = useState(false)
  const art = { brand, title, message, cta, logo }
  const issue = layoutIssue(art, design)

  useEffect(() => {
    let active = true
    let link = ''
    compose({ brand, title, message, cta, logo }, design, photo, style, height, whole).then(blob => {
      if (active) {
        link = URL.createObjectURL(blob)
        setUrl(link)
      }
    }).catch(() => { if (active) setFailed(true) })
    return () => {
      active = false
      if (link) URL.revokeObjectURL(link)
    }
  }, [photo, brand, title, message, cta, logo, style, height, whole, design])

  if (issue) return <p role="alert">{t(issue)}</p>
  if (failed) return <p role="alert">{t('Cannot render the artwork.')}</p>
  if (!url) return <p role="status">{t('Preparing layout…')}</p>
  return <>
    <img className="art-preview" src={url} onError={() => setFailed(true)}
      alt={t('Final artwork') + ' · ' + brand + ' · ' + [title, message, cta].join(' ')} />
    <label className="confirm"><input type="checkbox" checked={verified}
      onChange={e => setVerified(e.target.checked)} />
      {t('I checked the product, framing and copy. The photo has no invented text or logo.')}
    </label>
    {verified
      ? <a className="button primary" download={'shoppilot-' + number + '-' + style + '-1080x' + height + '.png'}
          href={url}>{t('Download PNG')} · 1080 × {height}</a>
      : <button type="button" disabled className="button">{t('Download PNG')} · 1080 × {height}</button>}
  </>
}

export function AdArtwork(props: Props) {
  const { t } = useLocale()
  const [style, setStyle] = useState<Style>('editorial')
  const [height, setHeight] = useState<Format>(1350)
  const [whole, setWhole] = useState(false)
  const initialDesign = { ...DEFAULT_DESIGN, ...paletteFromNotes(props.styleNotes || '') }
  const [design, setDesign] = useState<Design>(initialDesign)
  function update(values: Partial<Design>) { setDesign(current => ({ ...current, ...values })) }
  function applyPalette(name: keyof typeof PALETTES) { update(PALETTES[name]) }
  return <section className="artwork">
    <strong>{t('Final artwork')}</strong>
    <div className="art-options">
      <label>{t('Layout')}
        <select value={style} onChange={e => setStyle(e.target.value as Style)}>
          <option value="editorial">{t('Editorial')}</option>
          <option value="impact">{t('Impact')}</option>
        </select>
      </label>
      <label>{t('Format')}
        <select value={height} onChange={e => setHeight(Number(e.target.value) as Format)}>
          <option value={1350}>Instagram · 1080 × 1350</option>
          <option value={1080}>{t('Square')} · 1080 × 1080</option>
        </select>
      </label>
      <label className="confirm"><input type="checkbox" checked={whole}
        onChange={e => setWhole(e.target.checked)} />{t('Show entire photo')}</label>
    </div>
    <details className="design-panel" open>
      <summary>{t('Customize artwork')}</summary>
      <div className="design-presets">
        {Object.keys(PALETTES).map(name => <button type="button" className="button" key={name}
          onClick={() => applyPalette(name as keyof typeof PALETTES)}>{t(name)}</button>)}
      </div>
      <p className="design-note">{t('Choose a preset, then tune the colors to your brand palette or style notes.')}</p>
      <div className="design-options">
        <label>{t('Background color')}<input type="color" value={design.background}
          onChange={e => update({ background: e.target.value })} /></label>
        <label>{t('Title color')}<input type="color" value={design.titleColor}
          onChange={e => update({ titleColor: e.target.value })} /></label>
        <label>{t('Message color')}<input type="color" value={design.messageColor}
          onChange={e => update({ messageColor: e.target.value })} /></label>
        <label>{t('CTA color')}<input type="color" value={design.ctaColor}
          onChange={e => update({ ctaColor: e.target.value })} /></label>
        <label>{t('Font')}<select value={design.font} onChange={e => update({ font: e.target.value as Design['font'] })}>
          <option>Arial</option><option>Georgia</option><option>Trebuchet MS</option>
        </select></label>
        <label>{t('Text alignment')}<select value={design.alignment}
          onChange={e => update({ alignment: e.target.value as Design['alignment'] })}>
          <option value="left">{t('Left')}</option><option value="center">{t('Center')}</option>
        </select></label>
        <Range label={t('Text size')} value={design.fontScale} min={80} max={115}
          change={fontScale => update({ fontScale })} />
        <Range label={t('Text horizontal position')} value={design.textX} min={-30} max={30}
          change={textX => update({ textX })} />
        <Range label={t('Text vertical position')} value={design.textY} min={-24} max={24}
          change={textY => update({ textY })} />
        <Range label={t('CTA horizontal position')} value={design.ctaX} min={-40} max={40}
          change={ctaX => update({ ctaX })} />
        <Range label={t('CTA vertical position')} value={design.ctaY} min={-24} max={24}
          change={ctaY => update({ ctaY })} />
        <Range label={t('Photo zoom')} value={design.photoZoom} min={80} max={150}
          change={photoZoom => update({ photoZoom })} />
        <Range label={t('Photo horizontal position')} value={design.photoX} min={-20} max={20}
          change={photoX => update({ photoX })} />
        <Range label={t('Photo vertical position')} value={design.photoY} min={-20} max={20}
          change={photoY => update({ photoY })} />
        {props.logo && <>
          <Range label={t('Logo size')} value={design.logoScale} min={60} max={140}
            change={logoScale => update({ logoScale })} />
          <Range label={t('Logo horizontal position')} value={design.logoX} min={-32} max={32}
            change={logoX => update({ logoX })} />
          <Range label={t('Logo vertical position')} value={design.logoY} min={-32} max={32}
            change={logoY => update({ logoY })} />
        </>}
        <label className="confirm"><input type="checkbox" checked={design.showBrand}
          onChange={e => update({ showBrand: e.target.checked })} />{t('Show company name')}</label>
      </div>
      <button type="button" className="button" onClick={() => setDesign(initialDesign)}>{t('Reset design')}</button>
    </details>
    {/* A new layout must have its own preview and explicit visual verification. */}
    <Export key={JSON.stringify([props.number, props.photo.src, style, height, whole, design])} {...props} style={style} height={height} whole={whole} design={design} />
  </section>
}
