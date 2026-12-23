import { useEffect, useRef, useState } from 'react'
import { api, ApiError, type KnowledgeDocument, type Profile } from '../../api'
import { Icon } from '../../components/Icon'
import { useLocale } from '../../i18n'

const statuses = { indexing: 'Indexing…', ready: 'Ready', failed: 'Failed' }
type Pending = { action: 'replace'; file: File } | { action: 'delete'; doc: KnowledgeDocument }

export function KnowledgeBase({ profile, onAsk }: { profile: Profile; onAsk: () => void }) {
  const { t, error } = useLocale()
  const [docs, setDocs] = useState<KnowledgeDocument[] | null>(null)
  const [refresh, setRefresh] = useState(0)
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState('')
  const [notice, setNotice] = useState('')
  const [pending, setPending] = useState<Pending | null>(null)
  const picker = useRef<HTMLInputElement>(null)
  const locked = busy || !!pending

  useEffect(() => {
    const controller = new AbortController()
    const signal = controller.signal
    let timer: ReturnType<typeof setTimeout>
    async function load() {
      try {
        const items = await api.documents(profile.id, signal)
        if (signal.aborted) return
        setDocs(items)
        if (items.some(doc => doc.status === 'indexing')) timer = setTimeout(load, 1500)
      } catch (reason) {
        if (!signal.aborted) setFailure(reason instanceof ApiError ? reason.message : 'indexFailed')
      }
    }
    void load()
    return () => {
      controller.abort()
      clearTimeout(timer)
    }
  }, [profile.id, refresh])

  async function run(task: Pending, confirmed = false) {
    if (busy) return
    setPending(null)
    setFailure('')
    setNotice('')
    setBusy(true)
    try {
      if (task.action === 'delete') {
        await api.remove(profile.id, task.doc.id)
        setNotice('Document deleted.')
      } else {
        if (task.file.size > 5 * 1024 * 1024) throw new ApiError('fileTooLarge', 413)
        const doc = await api.upload(profile.id, task.file, confirmed)
        setNotice(doc.status === 'ready' ? 'This file is already available.' : 'File received. Check its status below.')
      }
      setRefresh(value => value + 1)
    } catch (reason) {
      if (reason instanceof ApiError && reason.message === 'duplicateName' && !confirmed) {
        setPending(task)
      } else {
        setFailure(reason instanceof ApiError ? reason.message : 'indexFailed')
      }
    } finally {
      setBusy(false)
    }
  }

  function documents(scope: KnowledgeDocument['scope']) {
    if (!docs) return null
    const group = docs.filter(d => d.scope === scope)
    const shared = scope === 'shared'
    if (!group.length) return <p>{t(shared ? 'No shared guides available.' : 'No private documents yet.')}</p>
    return (
      <ul className="doc-list">
        {group.map(doc => (
          <li key={doc.id}>
            <Icon name={shared ? 'book' : 'shield'} size={16} />
            <div>
              {shared && doc.status === 'ready'
                ? <a href={api.guide(doc.id)} target="_blank" rel="noopener noreferrer">{doc.name}</a>
                : <bdi>{doc.name}</bdi>}
              {doc.error && <p className="doc-error">{error(doc.error)}</p>}
            </div>
            <span className={'doc-status ' + doc.status}>{t(statuses[doc.status])}</span>
            {!shared && <button className="icon-button" disabled={locked}
              aria-label={t('Delete') + ' ' + doc.name} title={t('Delete')}
              onClick={() => { setPending({ action: 'delete', doc }); setNotice('') }}>
              <Icon name="trash" size={17} />
            </button>}
          </li>
        ))}
      </ul>
    )
  }

  return (
    <div className="knowledge">
      <h3>{t('Private documents')} · <bdi>{profile.business_name}</bdi></h3>
      <p>{t('Only this business uses these documents.')}</p>
      <div className="upload-row">
        <input ref={picker} type="file" hidden accept=".pdf,.txt,application/pdf,text/plain"
          onChange={event => {
            const file = event.target.files?.[0]
            event.target.value = ''
            if (file) void run({ action: 'replace', file })
          }} />
        <button className="button primary" disabled={locked} onClick={() => picker.current?.click()}>
          <Icon name="plus" size={17} />{t(busy ? 'Please wait…' : 'Upload a document')}
        </button>
        <p>{t('Select a PDF with selectable text or a UTF-8 TXT file. Maximum 5 MB.')}</p>
      </div>
      {failure && <div role="alert" className="error-banner">
        {error(failure)}
        <button disabled={locked} onClick={() => { setFailure(''); setRefresh(value => value + 1) }}>{t('Try again')}</button>
      </div>}
      {notice && <p role="status">{t(notice)}</p>}
      {pending && <div className="doc-confirm" role="alert">
        <bdi>{pending.action === 'delete' ? pending.doc.name : pending.file.name}</bdi>
        <p>{t(pending.action === 'delete'
          ? 'Delete this document? It will no longer be searched. Saved messages will remain.'
          : 'Replace the existing file? The old version stays available until the new one is ready.')}</p>
        <button className="button" onClick={() => setPending(null)}>{t('Cancel')}</button>
        <button className="button primary" onClick={() => void run(pending, true)}>
          {t(pending.action === 'delete' ? 'Delete' : 'Replace')}
        </button>
      </div>}
      {!docs && !failure && <p role="status">{t('Loading documents…')}</p>}
      <div aria-live="polite">{documents('private')}</div>
      <p>{t('Once a document is ready, close this window and ask about a product, price or service.')}</p>
      <h3>{t('Shared guides')}</h3>
      <p>{t('All businesses can consult these guides.')}</p>
      {documents('shared')}
      <button className="button" disabled={locked} onClick={onAsk}>
        <Icon name="chat" size={17} />{t('Ask a question')}
      </button>
    </div>
  )
}
