import { useLocale } from '../../i18n'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { api, ApiError, type Profile } from '../../api'
import { Dialog } from '../../components/Dialog'
import { Icon } from '../../components/Icon'
import { ProfileFields } from './ProfileFields'
import { ProfileProgress } from './ProfileProgress'
import { draftFrom, focusField, toInput, validate, type Field } from './profile'
import './onboarding.css'

const storageKey = 'shoppilot.profileId'

function rememberedId() {
  try {
    return localStorage.getItem(storageKey)
  } catch {
    return null
  }
}

function errorMessage(error: unknown) {
  return error instanceof ApiError ? error.message : 'Something went wrong. Please try again.'
}

export type SavedBusiness = Profile | 'loading' | 'error' | null

export function Onboarding({ onBusinessChange }: { onBusinessChange: (state: SavedBusiness) => void }) {
  const { t, error } = useLocale()
  const [profile, setProfile] = useState<Profile>()
  const [draft, setDraft] = useState(() => draftFrom())
  const [editing, setEditing] = useState(true)
  const [profileId, setProfileId] = useState(rememberedId)
  const [loading, setLoading] = useState(Boolean(profileId))
  const [loadError, setLoadError] = useState('')
  const [missing, setMissing] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const [preview, setPreview] = useState(false)
  const [submitted, setSubmitted] = useState(false)
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState('')
  const [notice, setNotice] = useState('')
  const [storageWarning, setStorageWarning] = useState('')
  const alert = useRef<HTMLDivElement>(null)
  const errors = validate(draft)

  // Share only confirmed server data. Unsaved form edits stay local to onboarding.
  useEffect(() => {
    onBusinessChange(loading ? 'loading' : loadError ? 'error' : profile ?? null)
  }, [loading, loadError, profile, onBusinessChange])

  useEffect(() => {
    if (!profileId) return
    const controller = new AbortController()
    const { signal } = controller
    api.getProfile(profileId, signal).then(saved => {
      if (signal.aborted) return
      setProfile(saved)
      setDraft(draftFrom(saved))
      setEditing(false)
    }).catch(error => {
      if (signal.aborted) return
      setMissing(error instanceof ApiError && [404, 422].includes(error.status))
      setLoadError(errorMessage(error))
    }).finally(() => {
      if (!signal.aborted) setLoading(false)
    })
    return () => controller.abort()
  }, [attempt, profileId])

  function change(field: Field, value: string) {
    setDraft(current => ({ ...current, [field]: value }))
    setSaveError('')
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (saving) return
    setSubmitted(true)
    const firstError = Object.keys(errors)[0] as Field | undefined
    if (firstError) {
      focusField(firstError)
      return
    }

    setSaving(true)
    setSaveError('')
    try {
      const saved = await api.saveProfile(toInput(draft), profile?.id)
      try {
        localStorage.setItem(storageKey, saved.id)
        setStorageWarning('')
      } catch {
        setStorageWarning('Keep this profile ID. Your browser could not save it.')
      }
      setNotice(profile ? 'Profile updated' : 'Profile saved')
      setProfile(saved)
      setDraft(draftFrom(saved))
      setEditing(false)
      setSubmitted(false)
      window.scrollTo(0, 0)
    } catch (error) {
      setSaveError(errorMessage(error))
      requestAnimationFrame(() => alert.current?.focus())
    } finally {
      setSaving(false)
    }
  }

  function cancel() {
    setDraft(draftFrom(profile))
    setSaveError('')
    setSubmitted(false)
    setEditing(false)
    window.scrollTo(0, 0)
  }

  function startNew() {
    try {
      localStorage.removeItem(storageKey)
    } catch {
      setStorageWarning('Browser storage is disabled. Your profile ID may not be remembered.')
    }
    setProfileId(null)
    setLoadError('')
    setMissing(false)
  }

  function retry() {
    setLoadError('')
    setLoading(true)
    setAttempt(attempt + 1)
  }

  if (loading) {
    return <div className="load-state" role="status"><span className="spinner" />{t('Loading your business profile…')}</div>
  }
  if (loadError) {
    return (
      <section className="card load-state" role="alert">
        <Icon name="alert" size={26} />
        <h2>{t('Couldn’t load your profile')}</h2>
        <p>{error(loadError)}</p>
        <button className="button primary" onClick={retry}>{t('Try again')}</button>
        {missing && <button className="button" onClick={startNew}>{t('Start a new profile')}</button>}
      </section>
    )
  }

  return (
    <>
      <div className="page-heading">
        <div>
          <h1>{t(editing ? (profile ? 'Edit business profile' : 'Business onboarding') : 'Business profile')}</h1>
          <p>{t(editing
            ? 'Tell us about your business to personalize your marketing experience.'
            : 'Review your saved business details and marketing goals.')}</p>
        </div>
        {editing
          ? <button className="button" onClick={() => setPreview(true)} disabled={saving}><Icon name="eye" size={18} />{t('Preview profile')}</button>
          : <button className="button primary" onClick={() => { setEditing(true); setNotice('') }}><Icon name="edit" size={17} />{t('Edit profile')}</button>}
      </div>
      {notice && <div className="notice" role="status"><Icon name="check" size={17} />{t(notice)}</div>}
      {storageWarning && <p className="error-banner" role="alert">{t(storageWarning)} {profile?.id}</p>}
      <div className="profile-layout">
        {editing ? (
          <form noValidate onSubmit={submit}>
            <fieldset disabled={saving} className="profile-sections">
              <ProfileFields draft={draft} errors={submitted ? errors : undefined} change={change} />
              {saveError && (
                <div className="error-banner" role="alert" tabIndex={-1} ref={alert}>
                  <Icon name="alert" size={19} />
                  <div><strong>{t('Couldn’t save profile')}</strong><p>{error(saveError)}</p></div>
                </div>
              )}
              <div className="actions">
                {profile
                  ? <button type="button" className="button" onClick={cancel}>{t('Cancel')}</button>
                  : <span className="storage-note"><Icon name="shield" size={17} />{t('Your data stays on this device')}</span>}
                <button type="submit" className="button primary">
                  {saving ? <span className="spinner" /> : <Icon name="save" size={17} />}
                  {t(saving ? 'Saving…' : profile ? 'Save changes' : 'Save profile')}
                </button>
              </div>
            </fieldset>
          </form>
        ) : (
          <div className="profile-sections"><ProfileFields draft={draft} readOnly /></div>
        )}
        <ProfileProgress errors={errors} editing={editing} />
      </div>
      {preview && (
        <Dialog title={t('Profile preview')} onClose={() => setPreview(false)}>
          <div className="preview">
            <ProfileFields draft={draft} readOnly />
            <button className="button primary" onClick={() => setPreview(false)}>{t('Back to form')}</button>
          </div>
        </Dialog>
      )}
    </>
  )
}
