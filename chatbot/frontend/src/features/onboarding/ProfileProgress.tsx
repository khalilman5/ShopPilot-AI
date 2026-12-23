import { useLocale } from '../../i18n'
import { Icon } from '../../components/Icon'
import { checklist, focusField, type Errors } from './profile'
import storeArt from '../../assets/storefront.svg'

export function ProfileProgress({ errors, editing }: { errors: Errors; editing: boolean }) {
  const { t, locale } = useLocale()
  const items = checklist.map(({ title, fields }) => ({
    title, first: fields[0], missing: fields.find(field => errors[field]),
  }))
  const percent = (items.filter(item => !item.missing).length / items.length) * 100

  return (
    <aside className="progress-panel" aria-label={t('Profile setup')}>
      <div className="card progress-card">
        <div className="illustration"><img src={storeArt} alt="" /></div>
        <div className="progress-content">
          <div className="progress-title">
            <h2>{t('Profile completion')}</h2>
            <strong>{new Intl.NumberFormat(locale, { style: 'percent' }).format(percent / 100)}</strong>
          </div>
          <progress value={percent} max={100} aria-label={t('Profile completion')} />
          <ul className="checklist">
            {items.map(({ title, first, missing }) => {
              const content = (
                <>
                  <span className="check">{!missing && <Icon name="check" size={14} />}</span>
                  <span className="sr-only">{t(missing ? 'Incomplete' : 'Complete')} </span>
                  {t(title)}
                </>
              )
              return (
                <li key={title} className={missing ? '' : 'complete'}>
                  {editing
                    ? <button type="button" onClick={() => focusField(missing ?? first)}>{content}</button>
                    : <span>{content}</span>}
                </li>
              )
            })}
          </ul>
        </div>
      </div>
      <div className="tip">
        <Icon name={editing ? 'bulb' : 'shield'} size={20} />
        <div>
          <h3>{t(editing ? 'Quick tip' : 'Saved locally')}</h3>
          <p>{t(editing
            ? 'Be specific about your audience. Include details like age, location, and interests to help define who you want to reach.'
            : 'Return using this browser to view or update your business profile.')}</p>
        </div>
      </div>
    </aside>
  )
}
