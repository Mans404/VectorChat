import { useEffect, useState } from 'react'
import { LanguageSwitch, Logo, Spinner } from './components/ui'
import { SessionProvider, useSession } from './auth/session'
import { LanguageProvider, useI18n } from './i18n/language'
import LoginPage from './pages/LoginPage'
import WorkspacePage from './pages/WorkspacePage'
import AdminPage from './pages/AdminPage'

type Tab = 'workspace' | 'admin'

function Shell() {
  const { status, email, isAdmin, signOut } = useSession()
  const { t } = useI18n()
  const [tab, setTab] = useState<Tab>('workspace')

  useEffect(() => {
    if (!isAdmin && tab === 'admin') setTab('workspace')
  }, [isAdmin, tab])

  if (status === 'signedOut') return <LoginPage />

  if (status === 'loading') {
    return (
      <div className="boot">
        <Logo />
        <Spinner />
      </div>
    )
  }

  return (
    <div className="app">
      <header className="topbar">
        <Logo />

        <nav className="tabs">
          <button
            type="button"
            className={tab === 'workspace' ? 'tab active' : 'tab'}
            aria-current={tab === 'workspace'}
            onClick={() => setTab('workspace')}
          >
            {t('nav.workspace')}
          </button>
          {isAdmin && (
            <button
              type="button"
              className={tab === 'admin' ? 'tab active' : 'tab'}
              aria-current={tab === 'admin'}
              onClick={() => setTab('admin')}
            >
              {t('nav.admin')}
            </button>
          )}
        </nav>

        <div className="topbar-end">
          <LanguageSwitch />
          <span className="who" dir="ltr" title={email}>
            {email}
          </span>
          <button type="button" className="btn btn-ghost btn-small" onClick={() => void signOut()}>
            {t('auth.logout')}
          </button>
        </div>
      </header>

      <main className="page">{tab === 'workspace' ? <WorkspacePage /> : <AdminPage />}</main>
    </div>
  )
}

export default function App() {
  return (
    <LanguageProvider>
      <SessionProvider>
        <Shell />
      </SessionProvider>
    </LanguageProvider>
  )
}
