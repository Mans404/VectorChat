import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { format, strings } from './strings'
import type { Lang, StringKey } from './strings'

const STORAGE_KEY = 'vectorchat.lang'

export type Translator = (key: StringKey, vars?: Record<string, string | number>) => string

type LanguageValue = {
  lang: Lang
  dir: 'rtl' | 'ltr'
  setLang: (next: Lang) => void
  t: Translator
}

const LanguageContext = createContext<LanguageValue | null>(null)

function initialLang(): Lang {
  try {
    const saved = localStorage.getItem(STORAGE_KEY)
    if (saved === 'ar' || saved === 'en') return saved
  } catch {
    /* storage can be blocked; Arabic is the default either way */
  }
  return 'ar'
}

export function LanguageProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>(initialLang)

  useEffect(() => {
    document.documentElement.lang = lang
    document.documentElement.dir = lang === 'ar' ? 'rtl' : 'ltr'
    try {
      localStorage.setItem(STORAGE_KEY, lang)
    } catch {
      /* ignore */
    }
  }, [lang])

  const t = useCallback<Translator>((key, vars) => format(strings[lang][key], vars), [lang])

  const value = useMemo<LanguageValue>(
    () => ({ lang, dir: lang === 'ar' ? 'rtl' : 'ltr', setLang: setLangState, t }),
    [lang, t],
  )

  return <LanguageContext.Provider value={value}>{children}</LanguageContext.Provider>
}

export function useI18n(): LanguageValue {
  const value = useContext(LanguageContext)
  if (!value) throw new Error('useI18n must be used inside LanguageProvider')
  return value
}
