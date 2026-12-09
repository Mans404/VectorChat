import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import Markdown from './Markdown'

const render = (text: string) => renderToStaticMarkup(<Markdown text={text} />)

const ANSWER = [
  '## الملخص',
  '',
  'هذه **إجابة** فيها *تأكيد* وكود مضمّن `add(1, 2)`، ورابط [إلى الموقع](https://example.com).',
  '',
  '- العنصر الأول',
  '- العنصر الثاني',
  '',
  '1. الأول',
  '2. الثاني',
  '',
  '| الأمر | الوصف |',
  '| --- | --- |',
  '| pip | مدير الحزم |',
  '',
  '> ملاحظة مهمة',
  '',
  '```python',
  '# تعليق داخل الكود',
  'def add(a, b):',
  '    return a + b',
  '```',
].join('\n')

describe('Markdown', () => {
  it('renders the blocks the model actually writes', () => {
    const html = render(ANSWER)
    expect(html).toContain('<h2 dir="auto">الملخص</h2>')
    expect(html).toContain('<strong>إجابة</strong>')
    expect(html).toContain('<em>تأكيد</em>')
    expect(html).toContain('<ul dir="auto">')
    expect(html).toContain('<ol dir="auto">')
    expect(html).toContain('<blockquote dir="auto">')
    expect(html).toContain('<table>')
    expect(html).toContain('<th>')
    expect(html).toContain('مدير الحزم')
  })

  it('keeps a paragraph, and the table wrapper, on automatic direction', () => {
    const html = render(ANSWER)
    expect(html).toContain('<p dir="auto">')
    expect(html).toContain('<div class="md-table" dir="auto" tabindex="0">')
  })

  it('forces code to LTR so bidi does not reorder it', () => {
    const html = render(ANSWER)
    expect(html).toContain('<pre dir="ltr">')
    expect(html).toContain('<code class="language-python" dir="ltr">')
    expect(html).toContain('def add(a, b):')
    // the "#" inside the fence is code, not a heading
    expect(html).not.toContain('<h1')
  })

  it('opens links in a new tab without leaking the opener', () => {
    const html = render('[الموقع](https://example.com)')
    expect(html).toContain('href="https://example.com"')
    expect(html).toContain('target="_blank"')
    expect(html).toContain('rel="noopener noreferrer"')
  })

  it('never renders raw HTML from the answer', () => {
    const html = render('<script>alert(1)</script>\n\n<img src=x onerror="alert(2)">\n\nعادي')
    expect(html).not.toContain('<script')
    expect(html).not.toContain('onerror')
    expect(html).not.toContain('<img')
    expect(html).toContain('عادي')
  })

  it('strips javascript: URLs', () => {
    const html = render('[اضغط](javascript:alert(1))')
    expect(html).not.toContain('javascript:')
    expect(html).not.toContain('alert(1)')
  })

  it('renders nothing for an empty answer instead of throwing', () => {
    expect(render('')).toBe('<div class="md" dir="auto"></div>')
  })
})
