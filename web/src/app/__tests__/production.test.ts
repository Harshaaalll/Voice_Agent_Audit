// Production basics: not-found route, local error log + scrubber, error boundary, footer privacy link.
import { afterEach, describe, expect, it, vi } from 'vitest'
import { createElement as h } from 'react'
import { renderToString } from 'react-dom/server'
import { hashPath, parseRoute, titleFor } from '../prefs'
import { NotFound } from '../NotFound'
import { ErrorBoundary, PlainErrorScreen } from '../ErrorBoundary'
import { ErrorNotice, ErrorScreen } from '../errorUi'
import {
  MAX_ERRORS,
  REMOVED,
  clearErrors,
  describeError,
  formatReport,
  getErrors,
  installGlobalErrorHandlers,
  isIgnorable,
  logError,
  scrub,
} from '../errorLog'
import { setKey } from '../keyStore'
import { Footer } from '../Header'

const text = (html: string) => html.replace(/<!-- -->/g, '').replace(/<[^>]+>/g, '').replace(/&amp;/g, '&').replace(/&#x27;/g, "'").replace(/&quot;/g, '"')

afterEach(() => {
  clearErrors()
  setKey(null)
})

describe('not-found route', () => {
  it('unknown "#/path" is notfound; empty, "#", "#/" and in-page anchors stay on landing', () => {
    expect(parseRoute('#/nonexistent').route).toBe('notfound')
    expect(parseRoute('#/studio/extra').route).toBe('notfound')
    expect(parseRoute('#/STUDIO').route).toBe('notfound')
    expect(parseRoute('#/not-found').route).toBe('notfound')
    for (const hash of ['', '#', '#/', '#/?tour=1', '#main']) expect(parseRoute(hash).route, hash).toBe('landing')
    expect(parseRoute('#how').route).toBe('how') // moved from Home to its own page
    expect(parseRoute('#/?tour=1').tour).toBe(true)
    expect(parseRoute('#/nope?tour=1')).toEqual({ route: 'notfound', tour: true })
  })
  it('names the page in the tab title', () => {
    expect(titleFor('notfound')).toBe('Page not found · Voice Agent Audit')
  })
  it('hashPath shows the path only, clipped', () => {
    expect(hashPath('#/nope?x=1')).toBe('/nope')
    expect(hashPath('')).toBe('/')
    expect(hashPath('#/' + 'a'.repeat(200)).length).toBe(80)
  })
  it('renders a page-not-found view with links back (React escapes the path)', () => {
    const html = renderToString(h(NotFound, { path: '/<img src=x onerror=alert(1)>' }))
    expect(text(html)).toContain('Page not found')
    expect(html).not.toContain('<img')
    for (const href of ['/', '/test-studio', '/bot-studio', '/monitor']) expect(html).toContain(`href="${href}"`)
  })
})

describe('scrub: no key, no user text in error details', () => {
  it('removes the key held in memory, wherever it appears', () => {
    setKey('my-secret-key-123')
    expect(scrub('failed with my-secret-key-123 at step 2')).toBe(`failed with ${REMOVED.key} at step 2`)
  })
  it('removes key-shaped strings, bearer tokens and key query params even when no key is held', () => {
    const s = scrub(
      'AIzaSyA1234567890abcdefghijklmnopqrstu x-goog-api-key: abc.def Bearer eyJhbGciOi.payload https://x.test/?key=zzz&model=g sk-live_abcdefghijk',
      null,
    )
    expect(s).not.toMatch(/AIzaSy|eyJhbGciOi|zzz|abc\.def|sk-live_/)
    expect(s).toContain('model=g')
  })
  it('removes quoted user text but keeps short identifiers', () => {
    expect(scrub(`Unexpected token 'h', "hello my name is Asha" is not valid JSON`, null)).toBe(
      `Unexpected token 'h', "${REMOVED.text}" is not valid JSON`,
    )
    expect(scrub("Cannot read properties of undefined (reading 'map')", null)).toBe("Cannot read properties of undefined (reading 'map')")
    expect(scrub(`bad value “${'x'.repeat(50)}”`, null)).toBe(`bad value “${REMOVED.text}”`)
  })
  it('removes emails and long numbers, keeps stack line:column numbers', () => {
    expect(scrub('call asha@example.com on 98765 43210', null)).toBe(`call ${REMOVED.email} on ${REMOVED.number}`)
    expect(scrub('at run (https://x.test/assets/index-a1.js:1234567:89)', null)).toContain(':1234567:89')
  })
  it('removes JSON values and tel: numbers, keeps file:line:col (revise 1)', () => {
    const s = scrub('Bad JSON {"phone":9876543210,"name":"Asha"} tel:9876543210 at f (main.tsx:12:5) at g (index-a1.js:1:2345678)', null)
    expect(s).not.toMatch(/9876543210|Asha/)
    expect(s).toContain('main.tsx:12:5')
    expect(s).toContain('index-a1.js:1:2345678')
  })
  it('removes URL-encoded emails and a URL-encoded copy of the key (revise 1)', () => {
    setKey('my/secret+key=9')
    const s = scrub(`GET /x?u=asha%40example.com&k=${encodeURIComponent('my/secret+key=9')}`)
    expect(s).not.toMatch(/asha|secret/)
  })
  it('handles non-strings', () => {
    expect(scrub(undefined, null)).toBe('')
    expect(scrub(42, null)).toBe('42')
  })
})

describe('describeError / logError', () => {
  it('records Error name, scrubbed message and a few stack lines', () => {
    setKey('KEY-abcdef')
    const err = new TypeError('boom KEY-abcdef "secret policy text"')
    const d = describeError(err, 'error')
    expect(d.name).toBe('TypeError')
    expect(d.message).toBe(`boom ${REMOVED.key} "${REMOVED.text}"`)
    expect(d.stack.length).toBeLessThanOrEqual(12)
    expect(d.stack.join('\n')).not.toContain('KEY-abcdef')
  })
  it('never serialises thrown objects (they may hold user data)', () => {
    const d = describeError({ policy: 'my private text', apiKey: 'AIza-whatever' }, 'unhandledrejection')
    expect(d.message).toBe('non-Error value (object)')
    expect(JSON.stringify(d)).not.toMatch(/private|AIza/)
  })
  it('keeps only the last MAX_ERRORS entries', () => {
    for (let i = 0; i < MAX_ERRORS + 5; i++) logError(new Error(`e${i}`), 'error')
    const list = getErrors()
    expect(list).toHaveLength(MAX_ERRORS)
    expect(list[0]!.message).toBe('e5')
    expect(list[list.length - 1]!.message).toBe(`e${MAX_ERRORS + 4}`)
  })
  it('long messages are clipped', () => {
    expect(describeError(new Error('x'.repeat(5000)), 'error').message.length).toBeLessThanOrEqual(300)
  })
})

describe('global handlers', () => {
  function fakeTarget() {
    const handlers = new Map<string, (e: Event) => void>()
    return {
      handlers,
      addEventListener: vi.fn((type: string, fn: (e: Event) => void) => handlers.set(type, fn)),
      removeEventListener: vi.fn((type: string) => handlers.delete(type)),
    }
  }
  it('records uncaught errors and unhandled rejections, ignores browser noise, and uninstalls', () => {
    const t = fakeTarget()
    const off = installGlobalErrorHandlers(t as never)
    t.handlers.get('error')!({ message: 'x', error: new Error('kaput'), filename: 'https://site/app.js' } as never)
    t.handlers.get('unhandledrejection')!({ reason: new Error('promise failed') } as never)
    t.handlers.get('error')!({ message: 'ResizeObserver loop completed with undelivered notifications.', filename: '' } as never)
    t.handlers.get('error')!({ message: 'oops', filename: 'chrome-extension://abc/x.js' } as never)
    expect(getErrors().map((e) => [e.kind, e.message])).toEqual([
      ['error', 'kaput'],
      ['unhandledrejection', 'promise failed'],
    ])
    off()
    expect(t.handlers.size).toBe(0)
  })
  it('isIgnorable', () => {
    expect(isIgnorable('Script error.')).toBe(true)
    expect(isIgnorable('Script error.', 'https://site/app.js')).toBe(false)
    expect(isIgnorable('TypeError: x')).toBe(false)
  })
})

describe('bug report text', () => {
  it('is markdown with the page and the last 5 errors, nothing else', () => {
    for (let i = 0; i < 7; i++) logError(new Error(`e${i}`), 'error', undefined, new Date('2026-12-26T10:00:00Z'))
    const r = formatReport(getErrors(), '#/studio')
    expect(r).toContain('- Page: #/studio')
    expect(r).toContain('Errors in this tab: 7 (last 5 shown)')
    expect(r).toContain('2026-12-26T10:00:00.000Z · error · Error: e6')
    expect(r).not.toContain(': e1\n')
    expect(formatReport([], '')).toContain('(none recorded)')
  })
})

describe('error boundary', () => {
  it('renders children when nothing failed', () => {
    expect(text(renderToString(h(ErrorBoundary, null, h('p', null, 'all good'))))).toBe('all good')
  })
  it('switches to the error screen and logs a scrubbed render error', () => {
    setKey('AIzaTESTKEY123456789')
    expect(ErrorBoundary.getDerivedStateFromError()).toEqual({ failed: true })
    const b = new ErrorBoundary({ children: null })
    b.setState = ((s: object) => Object.assign(b.state, s)) as never
    b.componentDidCatch(new Error('render broke with AIzaTESTKEY123456789'), { componentStack: '\n    at Studio\n    at App' } as never)
    Object.assign(b.state, ErrorBoundary.getDerivedStateFromError())
    // On the server the lazy full screen is not loaded yet, so the plain fallback renders (same report text).
    const html = renderToString(b.render() as never)
    const t = text(html)
    expect(t).toContain('Something went wrong')
    for (const label of ['Reload', 'Go home']) expect(t).toContain(label)
    expect(t).toContain('render · Error: render broke with ' + REMOVED.key)
    expect(t).toContain('at Studio')
    expect(html).not.toContain('AIzaTESTKEY')
  })
  it('the full error screen offers Reload, Go home and Copy error details, and links to a new GitHub issue', () => {
    const props = { entry: null, report: formatReport(getErrors(), '#/'), onReload: () => {}, onHome: () => {} }
    const t = text(renderToString(h(ErrorScreen, props)))
    for (const label of ['Something went wrong', 'Reload', 'Go home', 'Copy error details']) expect(t).toContain(label)
    expect(renderToString(h(ErrorScreen, props))).toContain('https://github.com/Harshaaalll/Voice_Agent_Audit/issues/new')
    expect(text(renderToString(h(PlainErrorScreen, props)))).toContain('Reload')
  })
  it('error screen shows the exact report text that "Copy error details" copies', () => {
    const html = renderToString(h(ErrorScreen, { entry: null, report: 'details here', onReload: () => {}, onHome: () => {} }))
    expect(text(html)).toContain('details here')
    expect(html).toContain('role="alert"')
  })
  it('the background notice renders nothing on the server and with no errors', () => {
    expect(renderToString(h(ErrorNotice))).toBe('')
  })
})

describe('footer', () => {
  it('links to the privacy and terms page', () => {
    const html = renderToString(h(Footer))
    expect(html).toContain('href="/privacy.html"')
    expect(text(html)).toContain('Privacy & terms')
  })
})
