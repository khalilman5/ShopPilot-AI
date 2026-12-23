import { useLocale } from '../../i18n'
import { useState } from 'react'
import { Icon, type IconName } from '../../components/Icon'
import { choices, labels, limits, sections, type Draft, type Errors, type Field } from './profile'

const placeholders: Partial<Draft> = {
  business_name: 'e.g. Atlas Coffee',
  industry: 'Select industry',
  location: 'e.g. Casablanca, Morocco',
  preferred_language: 'Select language',
  description: 'Briefly describe what your business does and what makes it unique...',
  target_audience: 'e.g. Young professionals aged 25–35 in urban areas',
  marketing_objective: 'Select objective',
  marketing_budget: '0.00',
}

const icons: Partial<Record<Field, IconName>> = {
  location: 'pin', preferred_language: 'globe', target_audience: 'users',
}

type FieldProps = {
  field: Field
  draft: Draft
  error?: string
  change: (field: Field, value: string) => void
}

function ProfileField({ field, draft, error, change }: FieldProps) {
  const { t, locale } = useLocale()
  const value = draft[field]
  const options = field in choices ? choices[field as keyof typeof choices] : null
  const [other, setOther] = useState(Boolean(value && options && !options.includes(value)))
  const icon = icons[field]
  const optional = field === 'description'
  const budget = field === 'marketing_budget'
  const props = {
    id: field,
    name: field,
    value: budget && locale === 'fr' ? value.replace('.', ',') : value,
    required: !optional,
    'aria-invalid': Boolean(error),
    'aria-describedby': error ? field + '-error' : undefined,
  }

  return (
    <div className={`field field-${field}`}>
      <label htmlFor={field}>
        {t(labels[field])} {optional ? <span className="optional">{t('(optional)')}</span> : <span className="required" aria-hidden="true">*</span>}
      </label>
      <div className={`control${icon ? ' with-icon' : ''}`}>
        {icon && <span className="leading-icon"><Icon name={icon} size={18} /></span>}
        {options ? (
          <>
            <select {...props} id={other ? field + '-choice' : field}
              aria-label={t(labels[field])} value={other ? '__custom' : value}
              className={!value && !other ? 'placeholder' : ''}
              onChange={event => {
                const custom = event.target.value === '__custom'
                setOther(custom)
                change(field, custom ? '' : event.target.value)
              }}>
              <option value="" disabled>{t(placeholders[field] ?? '')}</option>
              {options.map(item => <option key={item} value={item}>{t(item)}</option>)}
              <option value="__custom">{t('Other (specify)')}</option>
            </select>
            <span className="chevron"><Icon name="down" size={16} /></span>
          </>
        ) : optional ? (
          <>
            <textarea {...props} rows={3} placeholder={t(placeholders[field] ?? '')} maxLength={limits[field]}
              onChange={event => change(field, event.target.value)} />
            <span className="counter">{value.length} / {limits[field]}</span>
          </>
        ) : (
          <>
            <input {...props} placeholder={t(placeholders[field] ?? '')} maxLength={limits[field]}
              inputMode={budget ? 'decimal' : 'text'}
              onChange={event => change(field, budget ? event.target.value.replace(',', '.') : event.target.value)} />
            {budget && (
              <div className="currency">
                <select id="currency" name="currency" aria-label={t('Currency')} required value={draft.currency}
                  onChange={event => change('currency', event.target.value)}>
                  {choices.currency.map(code => <option key={code}>{code}</option>)}
                </select>
                <span className="chevron"><Icon name="down" size={15} /></span>
              </div>
            )}
          </>
        )}
      </div>
      {other && (
        <input {...props} className="custom-option" aria-label={`${t('Custom')} ${t(labels[field]).toLowerCase()}`}
          maxLength={limits[field]} placeholder={`${t('Enter')} ${t(labels[field]).toLowerCase()}`}
          onChange={event => change(field, event.target.value)} />
      )}
      {error && <span id={field + '-error'} className="field-error">{t(error)}</span>}
    </div>
  )
}

export function ProfileFields({ draft, errors, change, readOnly = false }: {
  draft: Draft
  errors?: Errors
  change?: FieldProps['change']
  readOnly?: boolean
}) {
  const { t, money } = useLocale()
  return sections.map(({ title, fields }, index) => (
    <section className="card form-section" key={title}>
      <h2><span className="tile"><Icon name={index === 0 ? 'store' : 'target'} size={21} /></span>{t(title)}</h2>
      {readOnly || !change ? (
        <dl className="field-grid">
          {fields.map(field => (
            <div className={`field field-${field}`} key={field}>
              <dt>{t(labels[field])}</dt>
              <dd dir="auto">{draft[field].trim()
                ? field === 'marketing_budget' && Number.isFinite(Number(draft[field]))
                  ? money(Number(draft[field]), draft.currency)
                  : field in choices ? t(draft[field]) : draft[field]
                : '—'}</dd>
            </div>
          ))}
        </dl>
      ) : (
        <div className="field-grid">
          {fields.map(field => (
            <ProfileField key={field} field={field} draft={draft} change={change} error={errors?.[field]} />
          ))}
        </div>
      )}
    </section>
  ))
}
