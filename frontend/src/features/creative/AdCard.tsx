import { useEffect, useState } from 'react'
import { ApiError, draftApi, type Ad, type Brief, type Profile } from './api'
import { useLocale } from './i18n'
import { AdImage } from './AdImage'

interface Props {
  ad: Ad
  number: number
  busy: boolean
  stale: boolean
  profile: Profile
  brief: Brief
  logo: HTMLImageElement | null
}

export function AdCard({ ad, number, busy, stale, profile, brief, logo }: Props) {
  const { t, error } = useLocale()
  const [qualityWarning, setQualityWarning] = useState(ad.quality_warning)
  const [title, setTitle] = useState(ad.title)
  const [body, setBody] = useState(ad.body)
  const [cta, setCta] = useState(ad.cta)
  const [result, setResult] = useState(ad.analysis)
  const [reformulated, setReformulated] = useState(!!ad.reformulated)
  const [changed, setChanged] = useState(false)
  const [checking, setChecking] = useState(false)
  const [reviewed, setReviewed] = useState(false)
  const [evidenceVersion, setEvidenceVersion] = useState<string | null>(null)
  const [feedback, setFeedback] = useState('')
  const [version, setVersion] = useState(ad.version)
  const [approval, setApproval] = useState('')
  const [approvedVersion, setApprovedVersion] = useState<string | null>(null)
  const [approving, setApproving] = useState(false)
  const clean = { title: title.trim(), body: body.trim(), cta: cta.trim() }
  const text = [clean.title, clean.body, clean.cta].join('\n')
  const validCopy = !!clean.title && !!clean.body && !!clean.cta &&
    clean.title.length <= 120 && clean.body.length <= 550 && clean.cta.length <= 100 && !text.includes('\0')
  const review = { ad_id: ad.ad_id, version, text, brief, ...clean }
  const client = draftApi(ad.review_token)
  const sensitive = !result || result.human_validation_required || result.status !== 'no_claim_detected'
  const evidenceConfirmed = evidenceVersion === version
  const ready = result && validCopy && reviewed && !changed && !stale && (!sensitive || evidenceConfirmed)
  const status = !validCopy ? 'Enter a title, message and CTA within the text limits.'
    : changed ? 'Recheck after editing.' : !result ? 'Analysis unavailable. Retry before approval.'
    : result.status === 'uncertain' ? 'Text too long. Review the entire draft.'
    : sensitive ? 'Potential sensitive claim. Check the evidence.'
    : 'No sensitive claim detected. This does not establish compliance.'

  useEffect(() => {
    if (stale) {
      void draftApi(ad.review_token).invalidate({ ad_id: ad.ad_id, version })
        .catch(() => setFeedback('Could not confirm cancellation. Recheck before continuing.'))
    }
  }, [stale, version, ad.ad_id, ad.review_token])

  function edit(field: 'title' | 'body' | 'cta', value: string) {
    if (field === 'title') setTitle(value)
    if (field === 'body') setBody(value)
    if (field === 'cta') setCta(value)
    setEvidenceVersion(null)
    setChanged(true)
    setReformulated(false)
    setQualityWarning(null)
    setApproval('')
    setApprovedVersion(null)
    setReviewed(false)
    setResult(null)
    setFeedback('')
    if (!changed) void client.invalidate({ ad_id: ad.ad_id, version })
      .catch(() => setFeedback('Could not confirm cancellation. Recheck before continuing.'))
  }

  function failed(error: unknown) {
    setEvidenceVersion(null)
    setResult(null)
    setReviewed(false)
    setApproval('')
    setApprovedVersion(null)
    setFeedback(error instanceof ApiError && error.status === 409
      ? 'Approval expired or context changed. Recheck the draft.'
      : 'Could not verify the draft. Please retry.')
  }

  async function check() {
    if (!validCopy) return
    setChecking(true)
    setEvidenceVersion(null)
    setReviewed(false)
    setApproval('')
    setApprovedVersion(null)
    setFeedback('')
    try {
      const response = await client.recheck(review)
      if (response.reformulated) {
        setTitle(response.title)
        setBody(response.body)
        setCta(response.cta)
      }
      setReformulated(!!response.reformulated)
      setQualityWarning(response.quality_warning)
      setVersion(response.version)
      setResult(response.analysis)
      setChanged(false)
    } catch (error) { failed(error) }
    finally { setChecking(false) }
  }

  async function approve() {
    if (!ready || approval || approving || checking) return
    setApproving(true)
    setFeedback('')
    try {
      const response = await client.approve(sensitive ? { ...review, evidence_confirmed_for: version } : review)
      setApproval(response.approval_token)
      setApprovedVersion(version)
    } catch (error) { failed(error) }
    finally { setApproving(false) }
  }

  async function copy() {
    try { await navigator.clipboard.writeText(text); setFeedback('Copied') }
    catch { setFeedback('Select the text and copy it manually.') }
  }

  return <article className="card">
    <h2>{t('Draft')} {number} · {t(ad.language)}</h2>
    {ad.origin === 'template'
      ? <p className="source-label">{t('Template fallback used; the language model did not provide a usable distinct draft.')}</p>
      : ad.source_model
        ? <p className="source-label">{t('Generated by')} {ad.source_model}</p>
        : <p className="source-label">{t('Language model source unavailable.')}</p>}
    <fieldset disabled={busy || checking || approving || stale}>
      <div className="ad-brand">
        {logo && <img src={logo.src} alt={t('Graphic logo (optional)')} />}
        <strong>{profile.business_name}</strong>
      </div>
      <label>{t('Title')}<input aria-label={t('Title')} lang={ad.language === 'French' ? 'fr' : 'en'}
        value={title} maxLength={120} onChange={event => edit('title', event.target.value)} /></label>
      <label>{t('Ad message')}<textarea aria-label={t('Ad message')} lang={ad.language === 'French' ? 'fr' : 'en'}
        rows={4} value={body} maxLength={550} onChange={event => edit('body', event.target.value)} /></label>
      <label>{t('Call to action')}<input aria-label={t('Call to action')} lang={ad.language === 'French' ? 'fr' : 'en'}
        value={cta} maxLength={100} onChange={event => edit('cta', event.target.value)} /></label>
      {reformulated && <p className="notice">{t('Qwen rewrote this draft after a ClaimGuard alert. Review the new wording before approval.')}</p>}
      {qualityWarning && <p role="alert" className="review">
        {t('Rewrite rejected. The previous text is shown.')} {error(qualityWarning)}
      </p>}
      <p role={sensitive && result ? 'alert' : 'status'} className={sensitive ? 'review' : 'notice'}>
        <strong>ClaimGuard</strong> · {t(status)}
      </p>
      {!changed && !stale && result && <>
        <label className="confirm"><input type="checkbox" checked={reviewed} disabled={approvedVersion === version}
          onChange={e => setReviewed(e.target.checked)} />{t('I checked the facts in this draft.')}</label>
        {sensitive && <label className="confirm review">
          <input type="checkbox" checked={evidenceConfirmed} disabled={approvedVersion === version}
            onChange={e => setEvidenceVersion(e.target.checked ? version : null)} />
          {t('I verified the supporting evidence for every claim and discount in this version.')}
        </label>}
      </>}
      <div className="actions">
        <button type="button" className="button" disabled={!validCopy} onClick={() => void check()}>
          {t(checking ? 'Checking…' : 'Recheck')}
        </button>
        <button type="button" className="button primary" disabled={!ready || !!approval || approvedVersion === version}
          onClick={() => void approve()}>
          {approvedVersion === version ? t(sensitive ? 'Human approval recorded' : 'Text approved') : t('Approve text')}
        </button>
        {approvedVersion === version && !approval && <button type="button" className="button" disabled={!ready}
          onClick={() => void approve()}>{t('Approve again for another image')}</button>}
        <button type="button" className="button" disabled={!ready} onClick={() => void copy()}>{t('Copy draft')}</button>
        <span role="status">{t(feedback)}</span>
      </div>
    </fieldset>
    {!stale && !changed && <AdImage key={version} profile={profile} review={review} number={number} logo={logo}
      approval={ready ? approval : ''} disabled={busy || checking || approving}
      consume={() => setApproval('')} />}
    {(changed || stale) && <button className="button" disabled>{t('Generate an image')}</button>}
  </article>
}
