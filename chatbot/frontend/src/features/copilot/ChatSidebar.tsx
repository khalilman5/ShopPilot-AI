import { useLocale } from '../../i18n'
import type { Profile } from '../../api'
import { Icon } from '../../components/Icon'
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

export function BusinessContext({ profile, onView }: { profile: Profile; onView: () => void }) {
  const { t, money } = useLocale()
  const budget = money(profile.marketing_budget, profile.currency)
  return (
    <section className="card business-context">
      <div className="rail-heading">
        <h2><Icon name="store" size={19} />{t('Business context')}</h2>
        <button type="button" className="icon-button" aria-label={t('View business context')} title={t('View business context')} onClick={onView}>
          <Icon name="eye" size={18} />
        </button>
      </div>
      <div className="context-business">
        <span className="avatar">{Array.from(profile.business_name)[0].toUpperCase()}</span>
        <div>
          <strong dir="auto">{profile.business_name}</strong>
          <p dir="auto">{profile.location}</p>
        </div>
      </div>
      <dl>
        <div><dt>{t('Goal')}</dt><dd dir="auto">{t(profile.marketing_objective)}</dd></div>
        <div><dt>{t('Budget')}</dt><dd>{budget}</dd></div>
        <div><dt>{t('Language')}</dt><dd dir="auto">Français</dd></div>
      </dl>
    </section>
  )
}
