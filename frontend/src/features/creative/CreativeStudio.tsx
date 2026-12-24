import { useState } from 'react'
import { api, type Ad, type Brief, type Profile } from './api'
import { useLocale } from './i18n'
import { Link } from 'react-router'
import { useCurrentUser } from '@/api/queries/auth'
import { useBusinessProfile } from '@/api/queries/business'
import { PageHeader } from '@/components/feedback/page-header'
import { AdCard } from './AdCard'
import { readLogo } from './composition'
import './creative.css'

export function CreativeStudio() {
  const profile = useBusinessProfile()
  const user = useCurrentUser()
  const saved = profile.data?.state === 'saved' ? profile.data.profile : null
  return <div className="space-y-6">
    <PageHeader title="Creative Studio" description="Créez des annonces pour votre boutique et vérifiez chaque affirmation avant diffusion." />
    {profile.isPending ? <p role="status">Chargement de la boutique…</p>
      : saved && user.data ? <Studio key={user.data.id} profile={saved} />
      : <div><p>{profile.error?.message ?? 'Enregistrez le profil de votre boutique pour créer une annonce.'}</p>
          <Link className="font-semibold text-primary" to="/app/business">Ouvrir Ma boutique</Link></div>}
  </div>
}

function Studio({ profile }: { profile: Profile }) {
  const { t, error } = useLocale()
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState('')
  const [batch, setBatch] = useState<{ ads: Ad[]; brief: Brief; profile: string; stale: boolean; logo: HTMLImageElement | null } | null>(null)
  const signature = JSON.stringify(profile)
  if (batch && !batch.stale && batch.profile !== signature) setBatch({ ...batch, stale: true })
  const stale = !!batch?.stale
  async function generate(form: HTMLFormElement) {
    const data = new FormData(form)
    const brief = {
      product: String(data.get('product')).trim(), language: data.get('language') as Brief['language'],
      channel: data.get('channel') as Brief['channel'], count: Number(data.get('count')),
      tone: data.get('tone') as Brief['tone'], notes: String(data.get('notes')),
    }
    if (batch?.ads.length && !window.confirm(t('Replace your current drafts and edits?'))) return
    setBusy(true)
    setFailure('')
    try {
      const file = data.get('logo')
      let logo = null
      if (file instanceof File && file.name) {
        try { logo = await readLogo(file) }
        catch {
          setFailure(t('Choose a valid PNG or JPEG logo up to 2 MB and 4096 pixels per side.'))
          return
        }
      }
      const ads = await api.generateAds(brief)
      setBatch({ ads, brief, profile: signature, stale: false, logo })
    } catch (e) {
      setFailure(error(e instanceof Error ? e.message : ''))
    } finally {
      setBusy(false)
    }
  }

  return <section className="studio">
    <header className="font-semibold">{[profile.business_name, profile.city].filter(Boolean).join(" · ")}</header>
    <form className="card" onChange={() => setBatch(old => old && { ...old, stale: true })}
      onSubmit={e => { e.preventDefault(); void generate(e.currentTarget) }}>
      <fieldset disabled={busy}>
        <label className="wide">{t('Product or service')}<input required pattern=".*\S.*" maxLength={160} name="product" /></label>
        <label>{t('Channel')}<select name="channel">{['Instagram', 'Facebook', 'LinkedIn', 'Google Ads'].map(x => <option key={x}>{x}</option>)}</select></label>
        <label>{t('Tone')}<select name="tone">{['friendly', 'professional', 'playful'].map(x => <option value={x} key={x}>{t(x)}</option>)}</select></label>
        <label>{t('Language')}<select name="language" defaultValue="French">
          {['French', 'English', 'both'].map(x => <option key={x} value={x}>{t(x)}</option>)}</select></label>
        <label>{t('Drafts per language')}<select name="count" defaultValue="3">{[1, 2, 3, 4, 5].map(n => <option key={n}>{n}</option>)}</select></label>
        <label className="wide">{t('Style notes (optional)')}<textarea rows={2} name="notes" maxLength={400} /></label>
        <label className="wide">{t('Graphic logo (optional)')}
          <input type="file" name="logo" accept="image/png,image/jpeg" />
          <small>{t('PNG or JPEG, 2 MB max. Use a symbol without text. It stays in this browser.')}</small>
        </label>
        <button className="button primary wide" type="submit">{t(busy ? 'Writing and checking drafts…' : 'Generate ads')}</button>
      </fieldset>
      {failure && <p role="alert">{failure}</p>}
    </form>
    <div className="drafts" aria-busy={busy}>
      <p role="status">{busy ? t('Writing and checking drafts…') : batch?.ads.length
        ? t('Drafts are temporary. Copy your work before leaving this page.') : t('Your drafts will appear here.')}</p>
      {stale && <p role="alert">{t('Brief or profile changed. Generate new drafts.')}</p>}
      {batch?.ads.map((ad, i) => <AdCard key={ad.ad_id} ad={ad} number={i + 1}
        busy={busy} stale={stale} profile={profile} brief={batch.brief} logo={batch.logo} />)}
    </div>
  </section>
}
