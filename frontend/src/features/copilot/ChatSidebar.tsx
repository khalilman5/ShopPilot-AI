// Marketing Copilot (Partie 2), auteur : roumaissaeeljzr-pixel
// Repris de feature/chatbot (b8861c0), chatbot/frontend/src/features/copilot/ChatSidebar.tsx
// ChatHistory : repris tel quel. BusinessContext : adapté au profil de Ma boutique
// (ville, objectifs, langue) ; le budget n'est pas affiché ici, il n'est jamais envoyé au Copilot.
import { Link } from 'react-router'

import { useLocale } from './i18n'
import { Icon } from './components/Icon'
import type { Chat } from './useChat'

export function ChatHistory({ chat, onSelect }: { chat: Chat; onSelect?: () => void }) {
  const { t, locale } = useLocale()
  const shortDate = new Intl.DateTimeFormat(locale, { day: 'numeric', month: 'short' })
  const chats = chat.session?.chats ?? []
  return (
    <div className="chat-history">
      <div className="rail-heading">
        <h2><Icon name="history" size={19} />{t('Chat history')}</h2>
        <button type="button" className="icon-button" title={t('Refresh conversations')}
          aria-label={t('Refresh conversations')} disabled={!!chat.operation}
          onClick={() => { onSelect?.(); void chat.open() }}>
          <Icon name="refresh" size={16} />
        </button>
      </div>
      {chats.length > 0 ? (
        <ul className="history-list">
          {chats.map(item => (
            <li key={item.id}>
              <button className="history-row" type="button" disabled={!!chat.operation}
                aria-current={item.id === chat.session?.current?.id ? 'true' : undefined}
                title={item.title ?? t('New conversation')} onClick={() => {
                  onSelect?.()
                  void chat.open(item)
                }}>
                <Icon name="message" size={16} />
                <span dir="auto">{item.title || t('New conversation')}</span>
                <time dateTime={item.updated_at}>{shortDate.format(new Date(item.updated_at))}</time>
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="history-note">{t(chat.operation === 'loading' ? 'Loading chats…'
          : chat.session ? 'Your saved conversations will appear here.' : 'History unavailable.')}</p>
      )}
    </div>
  )
}

export interface ShopSummary {
  business_name: string
  city: string | null
  goals: string
  language: string
}

export function BusinessContext({ shop }: { shop: ShopSummary }) {
  const { t } = useLocale()
  return (
    <section className="card business-context">
      <div className="rail-heading">
        <h2><Icon name="store" size={19} />{t('Business context')}</h2>
        <Link className="icon-button" to="/app/business" aria-label="Modifier dans Ma boutique" title="Modifier dans Ma boutique">
          <Icon name="edit" size={17} />
        </Link>
      </div>
      <div className="context-business">
        <span className="avatar">{(Array.from(shop.business_name)[0] ?? '?').toUpperCase()}</span>
        <div>
          <strong dir="auto">{shop.business_name}</strong>
          <p dir="auto">{shop.city ?? 'Ville non renseignée'}</p>
        </div>
      </div>
      <dl>
        <div><dt>{t('Goal')}</dt><dd dir="auto">{shop.goals || '—'}</dd></div>
        <div><dt>{t('Language')}</dt><dd dir="auto">{shop.language}</dd></div>
      </dl>
    </section>
  )
}
