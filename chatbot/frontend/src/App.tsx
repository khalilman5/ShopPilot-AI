import { Language, readChoice, saveChoice, uiKey, useLocale, type Locale } from './i18n'
import { useEffect, useState } from 'react'
import { api } from './api'
import { Dialog } from './components/Dialog'
import { Icon, type IconName } from './components/Icon'
import { Onboarding, type SavedBusiness } from './features/onboarding/Onboarding'
import { Copilot } from './features/copilot/Copilot'
import './App.css'

type Page = { slug: string; name: string; icon: IconName }

const onboarding: Page = { slug: 'onboarding', name: 'Business onboarding', icon: 'store' }
const workspace: Page[] = [
  { slug: 'dashboard', name: 'Dashboard', icon: 'dashboard' },
  onboarding,
]
const tools: Page[] = [
  { slug: 'copilot', name: 'Marketing Copilot', icon: 'chat' },
  { slug: 'strategy', name: 'Strategy Lab', icon: 'flask' },
  { slug: 'ml', name: 'ML & Explainable AI', icon: 'brain' },
  { slug: 'analytics', name: 'Campaign Analytics', icon: 'chart' },
]
const settings: Page = { slug: 'settings', name: 'Settings', icon: 'settings' }
const pages = [...workspace, ...tools, settings]

function currentPage() {
  return pages.find(page => page.slug === window.location.hash.slice(1)) ?? onboarding
}

function ConnectionStatus() {
  const { t } = useLocale()
  const [status, setStatus] = useState('Checking API')

  useEffect(() => {
    const controller = new AbortController()
    const check = async () => {
      try {
        const result = await api.health(controller.signal)
        setStatus(result.status === 'ok' ? 'API connected' : 'API offline')
      } catch {
        if (!controller.signal.aborted) setStatus('API offline')
      }
    }
    void check()
    const interval = setInterval(check, 30000)
    window.addEventListener('focus', check)
    return () => {
      controller.abort()
      clearInterval(interval)
      window.removeEventListener('focus', check)
    }
  }, [])

  return <span className="api-status" data-status={status} role="status">{t(status)}</span>
}

function App() {
  const [language, setLanguage] = useState<Locale>(() => readChoice(uiKey) === 'en' ? 'en' : 'fr')
  useEffect(() => {
    document.documentElement.lang = language
    saveChoice(uiKey, language)
  }, [language])
  return <Language.Provider value={language}><Workspace onLanguage={setLanguage} /></Language.Provider>
}

function Workspace({ onLanguage }: { onLanguage: (value: Locale) => void }) {
  const { t, locale } = useLocale()
  const [page, setPage] = useState(currentPage)
  const [collapsed, setCollapsed] = useState(false)
  const [menuOpen, setMenuOpen] = useState(false)
  const [helpOpen, setHelpOpen] = useState(false)
  const [business, setBusiness] = useState<SavedBusiness>('loading')
  const businessName = business && typeof business === 'object' ? business.business_name : ''
  const [chatOpened, setChatOpened] = useState(page.slug === 'copilot')
  const pageLabel = (item: Page) => t(item === onboarding && businessName ? 'Business profile' : item.name)
  const title = pageLabel(page)

  useEffect(() => {
    const navigate = () => {
      const next = currentPage()
      setPage(next)
      if (next.slug === 'copilot') setChatOpened(true)
      setMenuOpen(false)
      window.scrollTo(0, 0)
    }
    window.addEventListener('hashchange', navigate)
    return () => window.removeEventListener('hashchange', navigate)
  }, [])

  useEffect(() => {
    document.title = `${title} · ShopPilot AI`
  }, [title])

  useEffect(() => {
    if (!menuOpen) return
    const close = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setMenuOpen(false)
    }
    const desktop = matchMedia('(min-width: 961px)')
    const hideMenu = () => setMenuOpen(false)
    desktop.addEventListener('change', hideMenu)
    window.addEventListener('keydown', close)
    return () => {
      desktop.removeEventListener('change', hideMenu)
      window.removeEventListener('keydown', close)
    }
  }, [menuOpen])

  const link = (item: Page) => (
    <a key={item.slug} href={`#${item.slug}`} className="nav-link" title={pageLabel(item)}
      aria-label={pageLabel(item)} aria-current={page === item ? 'page' : undefined}
      onClick={() => setMenuOpen(false)}>
      <Icon name={item.icon} /><span>{pageLabel(item)}</span>
    </a>
  )

  return (
    <div className={`app-shell${collapsed ? ' collapsed' : ''}${menuOpen ? ' menu-open' : ''}`}>
      {menuOpen && <div className="scrim" onClick={() => setMenuOpen(false)} />}
      <aside className="sidebar" id="sidebar">
        <div className="brand-row">
          <a className="brand" href="#onboarding" aria-label="ShopPilot AI" onClick={() => setMenuOpen(false)}>
            <img src="/favicon.svg" width="39" height="39" alt="" />
            <span>ShopPilot <b>AI</b></span>
          </a>
          <button className="icon-button mobile" aria-label={t('Close navigation')} onClick={() => setMenuOpen(false)}><Icon name="close" /></button>
        </div>
        <nav aria-label={t('Main navigation')}>
          <div className="nav-group">
            <p>{t('Workspace')}</p>
            {workspace.map(link)}
          </div>
          <div className="nav-group">
            <p>{t('Marketing tools')}</p>
            {tools.map(link)}
          </div>
          <div className="nav-bottom">{link(settings)}</div>
        </nav>
        <a href="#onboarding" className="identity" title={businessName || t('My workspace')} onClick={() => setMenuOpen(false)}>
          <div className="avatar">{businessName ? Array.from(businessName)[0].toUpperCase() : <Icon name="building" />}</div>
          <div><strong>{businessName || t('My workspace')}</strong><span>{t('Local workspace')}</span></div>
        </a>
      </aside>

      <div className="workspace" inert={menuOpen}>
        <header className="topbar">
          <button className="icon-button desktop" aria-label={t(collapsed ? 'Expand sidebar' : 'Collapse sidebar')}
            aria-controls="sidebar" aria-expanded={!collapsed} onClick={() => setCollapsed(!collapsed)}>
            <Icon name="panel" />
          </button>
          <button className="icon-button mobile" aria-label={t('Open navigation')} aria-expanded={menuOpen}
            aria-controls="sidebar" onClick={() => setMenuOpen(true)}>
            <Icon name="menu" size={22} />
          </button>
          <a className="brand mobile" href="#onboarding" aria-label="ShopPilot AI">
            <img src="/favicon.svg" width="30" height="30" alt="" />
            <span>ShopPilot <b>AI</b></span>
          </a>
          <div className="breadcrumb desktop">
            <span>{t('Workspace')}</span><Icon name="right" size={15} />
            <strong>{title}</strong>
          </div>
          <ConnectionStatus />
          <label className="language-select">
            <Icon name="globe" size={16} />
            <select aria-label={t('Interface language')} value={locale}
              onChange={e => onLanguage(e.target.value as Locale)}>
              <option value="fr">{'Français'}</option>
              <option value="en">{'English'}</option>
            </select>
          </label>
          <button className="icon-button help" aria-label={t('Help')} title={t('Help')} onClick={() => setHelpOpen(true)}>
            <Icon name="help" size={21} />
          </button>
        </header>

        <main className={page.slug === 'copilot' ? 'copilot-main' : undefined}>
          {/* Keep unsaved form edits when switching between workspace pages. */}
          <div hidden={page !== onboarding}>
            <Onboarding onBusinessChange={setBusiness} />
          </div>
          {chatOpened && (
            <div hidden={page.slug !== 'copilot'}>
              <Copilot business={business} active={page.slug === 'copilot'} />
            </div>
          )}
          {page !== onboarding && page.slug !== 'copilot' && (
            <section className="card future">
              <span className="tile"><Icon name={page.icon} size={28} /></span>
              <span className="eyebrow">{t('Future module')}</span>
              <h1>{t(page.name)}</h1>
              <p>{t('This module is planned for a future release. You can set up and edit your business profile now.')}</p>
              <a href="#onboarding" className="button primary">{t('Go to onboarding')} <Icon name="right" size={17} /></a>
            </section>
          )}
        </main>
      </div>

      {helpOpen && (
        <Dialog title={t('Workspace help')} onClose={() => setHelpOpen(false)}>
          <div className="help-content">
            <h3>{t('Set up your business')}</h3>
            <p>{t('Complete the required fields on Business onboarding, then choose Save profile. You can preview your answers before saving.')}</p>
            <h3>{t('Return to your profile')}</h3>
            <p>{t('Your data is saved in a local SQLite database. This browser remembers the profile ID. Use the same browser and address to view or edit it later.')}</p>
            <h3>{t('Connection problems')}</h3>
            <p>{t('Make sure the FastAPI server is running. Keep this tab open while you reconnect so you don’t lose unsaved edits.')}</p>
            <h3>{t('Marketing Copilot')}</h3>
            <p>{t('Save a profile, then ask a question. Copilot uses your saved details, recent messages and relevant excerpts. Open Knowledge Base to add documents. Check that Ollama is running if replies fail.')}</p>
          </div>
        </Dialog>
      )}
    </div>
  )
}

export default App
