import { describe, expect, it } from 'vitest'
import { format, strings } from './strings'

const arKeys = Object.keys(strings.ar).sort()

function placeholders(value: string): string[] {
  return (value.match(/\{(\w+)\}/g) ?? []).sort()
}

describe('translations', () => {
  it('covers every Arabic key in English', () => {
    expect(Object.keys(strings.en).sort()).toEqual(arKeys)
  })

  it('uses the same placeholders in both languages', () => {
    for (const key of arKeys) {
      const ar = strings.ar[key as keyof typeof strings.ar]
      const en = strings.en[key as keyof typeof strings.en]
      expect(placeholders(en), key).toEqual(placeholders(ar))
    }
  })

  it('has no empty string', () => {
    for (const lang of ['ar', 'en'] as const) {
      for (const key of arKeys) {
        expect(strings[lang][key as keyof typeof strings.ar].trim().length, `${lang}:${key}`).toBeGreaterThan(0)
      }
    }
  })

  it('fills placeholders and leaves unknown ones alone', () => {
    expect(format('مشروع {id}', { id: 3 })).toBe('مشروع 3')
    expect(format('{a} and {b}', { a: 'x' })).toBe('x and {b}')
    expect(format('no placeholders')).toBe('no placeholders')
  })
})
