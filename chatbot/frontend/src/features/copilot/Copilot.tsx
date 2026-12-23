import { useEffect, useRef, useState } from 'react'
import { useLocale } from '../../i18n'
import { KnowledgeBase } from './KnowledgeBase'
import type { Profile, Source } from '../../api'
import { Dialog } from '../../components/Dialog'
import { Icon, type IconName } from '../../components/Icon'
import type { SavedBusiness } from '../onboarding/Onboarding'
import { ProfileFields } from '../onboarding/ProfileFields'
import { draftFrom } from '../onboarding/profile'
import { BusinessContext, ChatHistory } from './ChatSidebar'
import { useChat } from './useChat'
import './copilot.css'

const starters: [IconName, string][] = [
  ['users', 'How can I reach my target audience?'],
  ['wallet', 'How should I spend my marketing budget?'],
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

function WorkspaceChat({ profile, active }: { profile: Profile; active: boolean }) {
  const { t, number, error: explain } = useLocale()
  const chat = useChat(profile.id)
  const { session, operation, pending, error, draft } = chat
  const [panel, setPanel] = useState<'context' | 'history' | 'docs' | null>(null)
  const log = useRef<HTMLDivElement>(null)
  const composer = useRef<HTMLTextAreaElement>(null)
  const busy = !!operation
  const showHistory = !!session && (session.messages.length > 0 || !!pending)
  const loading = operation === 'loading' || operation === 'creating'

  useEffect(() => {
    if (active && log.current) {
      log.current.scrollTop = log.current.scrollHeight
    }
  }, [session, pending, active, error])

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
          <h1>{t('Marketing Copilot')}</h1>
          <p>{t('Get practical marketing advice tailored to your business.')}</p>
        </div>
        <button type="button" className="button primary" disabled={busy || !session}
          onClick={async () => { await chat.newChat(); composer.current?.focus() }}>
          <Icon name="plus" size={18} />{t('New chat')}
        </button>
      </div>
      <div className="chat-options">
        <button type="button" className="open-library" onClick={() => setPanel('docs')}>
          <Icon name="book" size={17} />{t('Knowledge Base')}
        </button>
        <span className="language-select">{t('AI replies')} · Français</span>
      </div>
      <div className="chat-toolbar">
        <button type="button" onClick={() => setPanel('context')}>
          <Icon name="store" size={17} />{t('Business context')}
        </button>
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
            ) : session && <Welcome name={profile.business_name} onPick={pick} />}
          </div>
          {error && (
            <div className="chat-error error-banner" role="alert">
              <Icon name="alert" size={18} />
              <span>{explain(error)}</span>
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
          <BusinessContext profile={profile} onView={() => setPanel('context')} />
          <section className="card history-card"><ChatHistory chat={chat} /></section>
        </aside>
      </div>
      {active && panel === 'docs' && (
        <Dialog title={t('Knowledge Base')} onClose={() => setPanel(null)}>
          <KnowledgeBase profile={profile} onAsk={() => {
            setPanel(null)
            requestAnimationFrame(() => composer.current?.focus())
          }} />
        </Dialog>
      )}
      {active && panel === 'history' && (
        <Dialog title={t('Conversations')} onClose={() => setPanel(null)}>
          <ChatHistory chat={chat} onSelect={() => setPanel(null)} />
        </Dialog>
      )}
      {active && panel === 'context' && (
        <Dialog title={t('Business context')} onClose={() => setPanel(null)}>
          <div className="preview">
            <ProfileFields draft={draftFrom(profile)} readOnly />
            <a className="button" href="#onboarding" onClick={() => setPanel(null)}>{t('Open business profile')}</a>
          </div>
        </Dialog>
      )}
    </section>
  )
}

export function Copilot({ business, active }: { business: SavedBusiness; active: boolean }) {
  const { t } = useLocale()
  if (business === 'loading') {
    return <div className="load-state" role="status"><span className="spinner" />{t('Loading your profile…')}</div>
  }
  if (!business || business === 'error') {
    return (
      <section className="card future">
        <span className="tile"><Icon name="chat" size={28} /></span>
        <h1>{t('Marketing Copilot')}</h1>
        <p>{t(business === 'error'
          ? 'Your saved profile could not be loaded. Open onboarding to reconnect before chatting.'
          : 'Save a business profile first so Copilot can use your audience, goals and budget.')}</p>
        <a className="button primary" href="#onboarding">{t('Go to onboarding')} <Icon name="right" size={17} /></a>
      </section>
    )
  }
  return <WorkspaceChat key={business.id} profile={business} active={active} />
}
