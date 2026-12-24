import { useEffect, useMemo, useRef, useState } from 'react'
import { AdArtwork } from './AdArtwork'
import { DEFAULT_DESIGN, layoutIssue } from './composition'
import { ApiError, imageApi, type Review, type ImageTicket, type Profile } from './api'
import { Sparkles } from 'lucide-react'
import { useLocale } from './i18n'

interface Props {
  profile: Profile
  review: Review
  approval: string
  consume: () => void
  number: number
  disabled: boolean
  logo: HTMLImageElement | null
}

const statusLabels = {
  idle: '', queued: 'Queued', running: 'Generating…', ready: 'Image ready', failed: 'Image error',
}

function errorLabel(code: number, submitted: boolean) {
  if (code === 409) return 'Approval expired or context changed. Recheck the draft.'
  if (code === 404) return submitted ? 'Image expired or unavailable. Generate a new one.' : 'Business profile unavailable.'
  if (code === 401 || code === 403) return 'Image access denied. Generate a new one.'
  if (code === 429) return 'Image queue full. Try again later.'
  if (code === 504) return 'Generation timed out. The job may still be running.'
  if (code === 503) return 'ComfyUI is unavailable. Try again later.'
  if (code === 422) return 'Check the product and try again.'
  if (!code) return submitted ? 'Connection interrupted. Resume to check the same job.'
    : 'No confirmation from the server. Check your connection before trying again.'
  return 'Could not load the image. Please retry.'
}

function pause(signal: AbortSignal) {
  return new Promise<void>((resolve) => {
    const timer = window.setTimeout(() => {
      signal.removeEventListener('abort', stop)
      resolve()
    }, 2000)
    function stop() {
      window.clearTimeout(timer)
      resolve()
    }
    signal.addEventListener('abort', stop, { once: true })
  })
}

export function AdImage(props: Props) {
  const { t } = useLocale()
  const [phase, setPhase] = useState<keyof typeof statusLabels>('idle')
  const [message, setMessage] = useState('')
  const [photo, setPhoto] = useState<HTMLImageElement | null>(null)
  const { logo, profile: { business_name: brand }, review: { title, body: copyMessage, cta } } = props
  const issue = useMemo(() => layoutIssue({ brand, title, message: copyMessage, cta, logo }, DEFAULT_DESIGN),
    [brand, title, copyMessage, cta, logo])
  const [resume, setResume] = useState<ImageTicket | null>(null)
  const active = useRef<AbortController | null>(null)
  const pending = phase === 'queued' || phase === 'running'

  useEffect(() => () => active.current?.abort(), [])
  useEffect(() => () => { if (photo) URL.revokeObjectURL(photo.src) }, [photo])

  async function generate() {
    if (issue || active.current || props.disabled || (!resume && !props.approval)) return
    const controller = new AbortController()
    active.current = controller
    // Four queued jobs at up to five minutes each, plus download time.
    const deadline = AbortSignal.timeout(21 * 60 * 1000)
    const signal = AbortSignal.any([controller.signal, deadline])
    let ticket = resume
    setPhase('queued')
    setMessage('')
    try {
      if (!ticket) {
        setPhoto(null)
        props.consume()
        ticket = await imageApi.start(props.review, props.approval, signal)
      }
      while (true) {
        signal.throwIfAborted()
        const result = await imageApi.status(ticket, signal)
        if (result.status === 'failed') {
          setResume(null)
          setPhase('failed')
          setMessage(errorLabel(result.error_status ?? 502, true))
          return
        }
        if (result.status === 'ready') break
        setPhase(result.status)
        await pause(signal)
      }
      const blob = await imageApi.png(ticket, signal)
      signal.throwIfAborted()
      const source = new Image()
      source.src = URL.createObjectURL(blob)
      try {
        await source.decode()
        signal.throwIfAborted()
        setPhoto(source)
      } catch {
        URL.revokeObjectURL(source.src)
        throw new ApiError('unexpected_response', 'PNG invalide', {status: 422})
      }
      setResume(null)
      setPhase('ready')
    } catch (err) {
      if (controller.signal.aborted) return
      const code = deadline.aborted ? 504 : err instanceof ApiError ? (err.status ?? 0) : 0
      setResume([401, 403, 404, 422].includes(code) ? null : ticket)
      setPhase('failed')
      setMessage(errorLabel(code, !!ticket))
    } finally {
      active.current = null
    }
  }

  return <section className="ad-image" aria-label={t('Ad image') + ' ' + props.number}>
    <div className="image-heading">
      <strong><Sparkles size={17} />RealVisXL</strong>
      <span role="status">{pending && <span className="spinner" />}{t(statusLabels[phase])}</span>
    </div>
    {message && <p role="alert">{t(message)}</p>}
    {issue && <p role="alert">{t(issue)}</p>}
    {photo && <AdArtwork photo={photo} logo={logo} title={title} message={copyMessage} cta={cta}
      brand={brand} number={props.number} styleNotes={props.review.brief.notes} />}
    <div className="actions">
      <button type="button" className="button generate-photo" disabled={!!issue || props.disabled || pending || (!resume && !props.approval)}
        onClick={generate}>{t(resume ? 'Resume tracking' : photo ? 'Generate another image' : 'Generate an image')}</button>
    </div>
    {photo && <small>{t('Change layouts without regenerating the photo. Download before leaving this page.')}</small>}
  </section>
}
