import type { Lang } from '../i18n/strings'

const cache = new Map<string, Intl.DateTimeFormat>()

/** Short, locale-aware date. Latin digits in both languages, so ids and dates read consistently. */
export function formatDate(iso: string | null | undefined, lang: Lang): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '—'

  const key = lang
  let formatter = cache.get(key)
  if (!formatter) {
    try {
      formatter = new Intl.DateTimeFormat(lang === 'ar' ? 'ar-EG' : 'en-GB', {
        day: 'numeric',
        month: 'short',
        year: 'numeric',
        numberingSystem: 'latn',
      } as Intl.DateTimeFormatOptions)
    } catch {
      formatter = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
    }
    cache.set(key, formatter)
  }

  try {
    return formatter.format(date)
  } catch {
    return iso.slice(0, 10)
  }
}
