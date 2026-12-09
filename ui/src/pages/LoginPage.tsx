import { useState } from 'react'
import type { FormEvent } from 'react'
import { Alert, LanguageSwitch, Logo } from '../components/ui'
import { useSession } from '../auth/session'
import { useI18n } from '../i18n/language'
import { describeError } from '../lib/errors'

type Mode = 'login' | 'register'

export default function LoginPage() {
  const { t } = useI18n()
  const { signIn, signUp } = useSession()
  const [mode, setMode] = useState<Mode>('login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    setError(null)
    setBusy(true)
    try {
      if (mode === 'login') await signIn(email.trim(), password)
      else await signUp(email.trim(), password)
    } catch (err) {
      setError(err)
    } finally {
      setBusy(false)
    }
  }

  function switchMode(next: Mode) {
    setMode(next)
    setError(null)
    setPassword('')
  }

  const submitting = mode === 'login' ? t('auth.signingIn') : t('auth.creating')
  const submitLabel = mode === 'login' ? t('auth.signIn') : t('auth.createAccount')

  return (
    <div className="auth-page">
      <div className="auth-card">
        <aside className="auth-brand">
          <Logo />
          <h1>{t('app.tagline')}</h1>
          <ul className="auth-points">
            <li>{t('app.bullet1')}</li>
            <li>{t('app.bullet2')}</li>
            <li>{t('app.bullet3')}</li>
          </ul>
        </aside>

        <section className="auth-form">
          <div className="auth-form-top">
            <LanguageSwitch />
          </div>

          <h2>{mode === 'login' ? t('auth.signInTitle') : t('auth.registerTitle')}</h2>
          <p className="muted">
            {mode === 'login' ? t('auth.signInSubtitle') : t('auth.registerSubtitle')}
          </p>

          <form onSubmit={onSubmit} noValidate>
            <div className="field">
              <label htmlFor="email">{t('auth.email')}</label>
              <input
                id="email"
                name="email"
                type="email"
                dir="ltr"
                autoComplete="email"
                autoCapitalize="none"
                spellCheck={false}
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                required
              />
            </div>

            <div className="field">
              <label htmlFor="password">{t('auth.password')}</label>
              <input
                id="password"
                name="password"
                type="password"
                dir="ltr"
                autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                required
              />
              {mode === 'register' && <p className="hint">{t('auth.passwordHint')}</p>}
            </div>

            {error !== null && <Alert>{describeError(error, t)}</Alert>}

            <button className="btn btn-primary btn-block" type="submit" disabled={busy}>
              {busy ? submitting : submitLabel}
            </button>
          </form>

          <p className="switch-line">
            {mode === 'login' ? t('auth.noAccount') : t('auth.haveAccount')}{' '}
            <button
              type="button"
              className="link"
              onClick={() => switchMode(mode === 'login' ? 'register' : 'login')}
            >
              {mode === 'login' ? t('auth.createAccountLink') : t('auth.signInLink')}
            </button>
          </p>
        </section>
      </div>
    </div>
  )
}
