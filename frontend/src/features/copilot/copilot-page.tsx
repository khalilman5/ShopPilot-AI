// Marketing Copilot (Partie 2), auteur : roumaissaeeljzr-pixel
// Repris de feature/chatbot (b8861c0), chatbot/frontend/src/features/copilot/Copilot.tsx
// Adapté pour ShopPilot :
// - le profil vient de Ma boutique (aucun second profil, pas d'onboarding propre au Copilot) ;
// - le bouton « Base de connaissances » et ses dialogues sont reportés à la phase RAG
//   (KnowledgeBase.tsx reste sur feature/chatbot) ;
// - la suggestion sur le budget est remplacée : le budget n'est pas transmis au Copilot ;
// - les messages d'erreur déjà en français (session, réseau, profil) sont affichés tels quels.
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'

import { PageHeader } from '@/components/feedback/page-header'
import { useCurrentUser } from '@/api/queries/auth'
import { useBusinessOptions, useBusinessProfile } from '@/api/queries/business'
import type { Source } from './api'
import { Dialog } from './components/Dialog'
import { Icon, type IconName } from './components/Icon'
import { useLocale } from './i18n'
import { BusinessContext, ChatHistory, type ShopSummary } from './ChatSidebar'
import { useChat } from './useChat'
import './copilot.css'
import './copilot-theme.css'

const TITLE = 'Marketing Copilot'
const DESCRIPTION = 'Posez vos questions marketing : le copilote répond à partir du profil de votre boutique.'

const starters: [IconName, string][] = [
  ['users', 'How can I reach my target audience?'],
  ['target', 'Quels canaux privilégier pour ma boutique ?'],
  ['chart', 'Which metrics should I track for my goal?'],
]

function Welcome({ name, onPick }: { name: string; onPick: (text: string) => void }) {
  const { t } = useLocale()
  return (
    <div className="chat-welcome">
      <div className="copilot-mark" aria-hidden="true">
        <Icon name="sparkle" size={34} />
        <span>✦</span><span>✦</span>
      </div>
      <h2>{t('How can I help today?')}</h2>
      <p>{t('Ask a marketing question about')} <bdi>{name}</bdi>.</p>
      <div className="starters">
        {starters.map(([icon, question]) => (
          <button type="button" key={icon} onClick={() => onPick(t(question))}>
            <Icon name={icon} size={18} />{t(question)}<Icon name="suggest" size={16} />
          </button>
        ))}
      </div>
    </div>
  )
}

function Bubble({ user, content, sources }: { user: boolean; content: string; sources?: Source[] }) {
  const { t } = useLocale()
  return (
    <div className={user ? 'bubble-row from-user' : 'bubble-row'}>
      {!user && <span className="chat-avatar"><Icon name="sparkle" size={17} /></span>}
      <span className="sr-only">{t(user ? 'You' : 'Marketing Copilot')}</span>
      <div className="bubble" dir="auto">
        {user ? content : content.split(/(\*\*[^*\n]+\*\*)/g).map((part, i) =>
          i % 2 ? <strong key={i}>{part.slice(2, -2)}</strong> : part)}
        {!user && !!sources?.length && <details className="chat-sources">
          <summary>{t('Verified sources')} ({sources.length})</summary>
          {sources.map(s => <div key={s.document_id + '-' + s.chunk_id}>
            <bdi>{s.name}</bdi>{s.page !== null && ' · p. ' + s.page}
          </div>)}
        </details>}
      </div>
    </div>
  )
}

function WorkspaceChat({ shop, storageKey }: { shop: ShopSummary; storageKey: string }) {
  const { t, number } = useLocale()
  const chat = useChat(storageKey)
  const { session, operation, pending, error, draft } = chat
  const [panel, setPanel] = useState<'history' | null>(null)
  const log = useRef<HTMLDivElement>(null)
  const composer = useRef<HTMLTextAreaElement>(null)
  const busy = !!operation
  const showHistory = !!session && (session.messages.length > 0 || !!pending)
  const loading = operation === 'loading' || operation === 'creating'
  // His messages are English keys translated by his dictionary; ours are already French.
  const shown = error && t(error)

  useEffect(() => {
    if (log.current) {
      log.current.scrollTop = log.current.scrollHeight
    }
  }, [session, pending, error])

  function pick(text: string) {
    chat.setDraft(text)
    composer.current?.focus()
  }

  async function send() {
    await chat.send('French')
    composer.current?.focus({ preventScroll: true })
  }

  return (
    <section className="copilot">
      <div className="page-heading">
        <div>
          <h1>{TITLE}</h1>
          <p>{t('Get practical marketing advice tailored to your business.')}</p>
        </div>
        <button type="button" className="button primary" disabled={busy || !session}
          onClick={async () => { await chat.newChat(); composer.current?.focus() }}>
          <Icon name="plus" size={18} />{t('New chat')}
        </button>
      </div>
      <div className="chat-options">
        <span className="language-select">{t('AI replies')} · Français</span>
      </div>
      <div className="chat-toolbar">
        <Link to="/app/business" className="chat-toolbar-link">
          <Icon name="store" size={17} />{t('Business context')}
        </Link>
        <button type="button" onClick={() => setPanel('history')}>
          <Icon name="history" size={17} />{t('Chat history')}
        </button>
      </div>
      <div className="chat-layout">
        <section className="card chat-card" aria-label={t('Conversation')}>
          <div className="chat-log" role="log" aria-label={t('Messages')} ref={log} tabIndex={0}>
            {loading ? (
              <div className="load-state" role="status"><span className="spinner" />
                {t(operation === 'creating' ? 'Creating conversation…' : 'Loading conversation…')}
              </div>
            ) : showHistory ? (
              <div className="chat-turns">
                {session.messages.map(message => (
                  <Bubble key={message.id} user={message.role === 'user'} content={message.content} sources={message.sources} />
                ))}
                {pending && (
                  <>
                    <Bubble user content={pending} />
                    <div className="responding" role="status"><span className="spinner" />{t('Copilot is responding…')}</div>
                  </>
                )}
              </div>
            ) : session && <Welcome name={shop.business_name} onPick={pick} />}
          </div>
          {shown && (
            <div className="chat-error error-banner" role="alert">
              <Icon name="alert" size={18} />
              <span>{shown}</span>
              <button type="button" disabled={busy} onClick={() => chat.open()}>{t('Reload chat')}</button>
            </div>
          )}
          <form className="chat-composer" onSubmit={event => { event.preventDefault(); void send() }}>
            <textarea ref={composer} aria-label={t('Message Marketing Copilot')} dir="auto"
              placeholder={t('Ask your marketing question…')} rows={2} maxLength={2000}
              disabled={busy || !session} value={pending ? '' : draft}
              onChange={event => chat.setDraft(event.target.value)}
              onKeyDown={event => {
                if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
                  event.preventDefault()
                  if (!busy && draft.trim()) void send()
                }
              }} />
            <div className="composer-tools">
              <span className="key-hint">{t('Enter to send · Shift + Enter for a new line')}</span>
              <span className="char-count">{draft.length > 1500 && !pending && `${number.format(draft.length)} / ${number.format(2000)}`}</span>
              <button className="send-button" type="submit" title={t('Send message')} aria-label={t('Send message')}
                disabled={busy || !session || !draft.trim()}>
                {pending ? <span className="spinner" /> : <Icon name="send" size={20} />}
              </button>
            </div>
          </form>
          <p className="chat-note">{t('AI can make mistakes. Check important details.')}</p>
        </section>

        <aside className="chat-rail" aria-label={t('Chat details')}>
          <BusinessContext shop={shop} />
          <section className="card history-card"><ChatHistory chat={chat} /></section>
        </aside>
      </div>
      {panel === 'history' && (
        <Dialog title={t('Conversations')} onClose={() => setPanel(null)}>
          <ChatHistory chat={chat} onSelect={() => setPanel(null)} />
        </Dialog>
      )}
    </section>
  )
}

const LANGUAGES: Record<string, string> = { fr: 'Français', ary: 'Darija marocaine' }

export function CopilotPage() {
  const profile = useBusinessProfile()
  const options = useBusinessOptions()
  const user = useCurrentUser()
  const saved = profile.data?.state === 'saved' ? profile.data.profile : null

  if (saved && user.data) {
    const labels = new Map((options.data?.objectives ?? []).map(o => [o.value, o.label]))
    const shop: ShopSummary = {
      business_name: saved.business_name,
      city: saved.city ?? null,
      goals: saved.objectives.map(o => labels.get(o) ?? o).join(', '),
      language: LANGUAGES[saved.preferred_language] ?? saved.preferred_language,
    }
    return <div className="copilot-scope"><WorkspaceChat key={user.data.id} shop={shop} storageKey={user.data.id} /></div>
  }

  return (
    <div className="space-y-6">
      <PageHeader title={TITLE} description={DESCRIPTION} />
      <div className="copilot-scope">
        {profile.isPending ? (
          <div className="load-state" role="status"><span className="spinner" />Chargement du profil de votre boutique…</div>
        ) : (
          <section className="card future">
            <span className="tile"><Icon name="chat" size={28} /></span>
            <p>{profile.isError
              ? profile.error.message
              : "Enregistrez d'abord le profil de votre boutique : le copilote s'appuie sur votre activité, votre ville, vos clients et vos objectifs."}</p>
            <Link className="button primary" to="/app/business">Ouvrir Ma boutique <Icon name="right" size={17} /></Link>
          </section>
        )}
      </div>
    </div>
  )
}
