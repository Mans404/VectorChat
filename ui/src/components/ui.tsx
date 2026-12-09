import type { ReactNode } from 'react'
import { useI18n } from '../i18n/language'

export function Logo() {
  return (
    <span className="brand">
      <svg className="brand-mark" viewBox="0 0 32 32" aria-hidden="true" focusable="false">
        <rect width="32" height="32" rx="9" fill="currentColor" />
        <path d="M9 11.5h9M9 16h14M9 20.5h6" stroke="#fff" strokeWidth="2.4" strokeLinecap="round" />
      </svg>
      <span className="brand-name">VectorChat</span>
    </span>
  )
}

export function LanguageSwitch() {
  const { lang, setLang, t } = useI18n()
  return (
    <div className="lang-switch" role="group" aria-label={t('auth.language')}>
      <button
        type="button"
        className={lang === 'ar' ? 'lang-option active' : 'lang-option'}
        aria-pressed={lang === 'ar'}
        onClick={() => setLang('ar')}
      >
        العربية
      </button>
      <button
        type="button"
        className={lang === 'en' ? 'lang-option active' : 'lang-option'}
        aria-pressed={lang === 'en'}
        onClick={() => setLang('en')}
      >
        EN
      </button>
    </div>
  )
}

export function Alert({ tone = 'error', children }: { tone?: 'error' | 'warn' | 'ok'; children: ReactNode }) {
  return (
    <div className={`alert alert-${tone}`} role={tone === 'error' ? 'alert' : 'status'}>
      {children}
    </div>
  )
}

export function Spinner() {
  return <span className="spinner" aria-hidden="true" />
}
