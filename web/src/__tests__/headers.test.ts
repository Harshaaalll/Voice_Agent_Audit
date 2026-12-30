// The safety headers in vercel.json: what they say, and that the built pages can live with them.
import { beforeAll, describe, expect, it } from 'vitest'
import { build, mergeConfig, type Plugin, type Rollup } from 'vite'
import { siteConfig } from '../../vite.config'
import { pageHeaders } from '../../build/headers'
import { FIXTURE } from './label-fixture.config'

const raw = import.meta.glob(['../../vercel.json', '../../public/*.html'], { query: '?raw', import: 'default', eager: true }) as Record<string, string>
const VERCEL = raw['../../vercel.json']!
const headers = () => pageHeaders(VERCEL)
const policy = () => headers()['Content-Security-Policy']!

/** The hash a browser computes: of the text with LF line ends, whatever the file on disk has. */
async function hashOf(script: string): Promise<string> {
  const bytes = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(script.replace(/\r\n?/g, '\n')))
  return `'sha256-${btoa(String.fromCharCode(...new Uint8Array(bytes)))}'`
}

const attr = (attrs: string, name: string) => {
  const m = new RegExp(`(?:^|\\s)${name}(?:\\s*=\\s*(?:"([^"]*)"|'([^']*)'|([^\\s"'>]+)))?(?=\\s|/|$)`, 'i').exec(attrs)
  return m ? (m[1] ?? m[2] ?? m[3] ?? '') : null
}
const COMMENT_SCRIPT_OR_TAG = /<!--(?:-?>|[\s\S]*?--!?>)|<script\b((?:"[^"]*"|'[^']*'|[^>"'])*)>([\s\S]*?)<\/script\s*>|<([a-z][^\s/>]*)((?:"[^"]*"|'[^']*'|[^>"'])*)>/gi

/** Inline scripts that run (JSON-LD is data and does not run), and everything the policy blocks whatever its hashes are. */
function scan(html: string): { inline: string[]; blocked: string[] } {
  const inline: string[] = []
  const blocked: string[] = []
  const local = (url: string | null) => url === null || /^\/(?!\/)/.test(url)
  for (const [, scriptAttrs, code, tag, attrs] of html.matchAll(COMMENT_SCRIPT_OR_TAG)) {
    const all = scriptAttrs ?? attrs ?? ''
    if (/(?:^|[\s"'/])on[a-z]+\s*=/i.test(all.replace(/"[^"]*"|'[^']*'/g, '""'))) blocked.push(`handler: ${all.trim()}`)
    if (/=\s*["']?\s*javascript:/i.test(all)) blocked.push(`javascript: address: ${all.trim()}`)
    if (scriptAttrs !== undefined) {
      const src = attr(scriptAttrs, 'src')
      if (!local(src)) blocked.push(`script from ${src}`)
      else if (src === null && attr(scriptAttrs, 'type')?.toLowerCase() !== 'application/ld+json') inline.push(code!)
    } else if (/^(base|iframe|frame|object|embed|form|audio|video)$/i.test(tag ?? '')) blocked.push(`<${tag}>`)
    else if (/^link$/i.test(tag ?? '') && /stylesheet|preload|icon|manifest/i.test(attr(all, 'rel') ?? '') && !local(attr(all, 'href'))) blocked.push(`link to ${attr(all, 'href')}`)
    else if (/^img$/i.test(tag ?? '') && !local(attr(all, 'src'))) blocked.push(`image from ${attr(all, 'src')}`)
  }
  return { inline, blocked }
}

const pages: Record<string, string> = {}
let code = ''

beforeAll(async () => {
  const config = mergeConfig(siteConfig(FIXTURE), { configFile: false, logLevel: 'silent', build: { write: false } })
  const { output } = (await build(config)) as Rollup.RollupOutput
  for (const o of output) {
    if (o.type === 'chunk') code += o.code
    else if (o.fileName.endsWith('.html')) pages[o.fileName] = String(o.source)
  }
  for (const [file, html] of Object.entries(raw)) if (file.endsWith('.html')) pages[file.split('/').pop()!] = html
}, 60_000)

describe('vercel.json', () => {
  it('holds headers for every address and nothing else', () => {
    const json = JSON.parse(VERCEL) as { headers: { source: string }[] }
    expect(Object.keys(json).filter((k) => k !== '$schema')).toEqual(['headers'])
    expect(json.headers.map((h) => h.source)).toEqual(['/(.*)'])
  })

  it('has exactly these headers and this policy, with one hash for each inline script of the pages', async () => {
    const { 'Content-Security-Policy': csp, ...others } = headers()
    expect(others).toEqual({
      'X-Content-Type-Options': 'nosniff',
      'Referrer-Policy': 'strict-origin-when-cross-origin',
      'X-Frame-Options': 'DENY',
      'Permissions-Policy': 'camera=(), microphone=(), geolocation=()',
    })
    const hashes = new Set(await Promise.all(Object.values(pages).flatMap((html) => scan(html).inline).map(hashOf)))
    expect(hashes.size).toBe(1)
    // A new entry here opens the site to something. Change it only on purpose, and say why in docs/DECISIONS.md (D-026).
    expect(csp!.split('; ')).toEqual([
      "default-src 'none'",
      `script-src 'self' ${[...hashes].join(' ')}`,
      "style-src 'self' 'unsafe-inline'",
      "img-src 'self' data:",
      "font-src 'self'",
      "connect-src 'self' https://generativelanguage.googleapis.com",
      "base-uri 'none'",
      "form-action 'none'",
      "frame-ancestors 'none'",
      "object-src 'none'",
      "manifest-src 'self'",
    ])
  })

  it('is refused by pageHeaders when it does more than set headers everywhere', () => {
    const json = JSON.parse(VERCEL) as { headers: object[] }
    for (const bad of [{ ...json, rewrites: [] }, { headers: [] }, { headers: [...json.headers, ...json.headers] }, { headers: [{ ...json.headers[0], source: '/label' }] }])
      expect(() => pageHeaders(JSON.stringify(bad))).toThrow(/vercel\.json/)
  })
})

describe('the built pages', () => {
  it('are all looked at', () => {
    expect(Object.keys(pages).sort()).toEqual(
      ['404.html', 'privacy.html', 'index.html', ...['how-it-works', 'callers', 'rules', 'checklist', 'test-studio', 'bot-studio', 'monitor', 'connect', 'label'].map((p) => `${p}/index.html`)].sort(),
    )
  })

  it('have nothing the policy blocks', async () => {
    for (const [file, html] of Object.entries(pages)) {
      const { inline, blocked } = scan(html)
      expect(blocked, file).toEqual([])
      for (const script of inline) expect(policy(), `${file}: an inline script without its hash. New hash: ${await hashOf(script)}`).toContain(await hashOf(script))
    }
    expect(code).not.toMatch(/\beval\s*\(|\bnew Function\b/)
  })

  it('would not pass with a changed or added inline script, a handler or something from another site', async () => {
    const home = pages['index.html']!
    const changed = scan(home.replace("'vaa.theme'", "'vaa.theme2'")).inline
    expect(changed).toHaveLength(1)
    expect(policy()).not.toContain(await hashOf(changed[0]!))
    const [before] = scan(home).inline
    expect(await hashOf(before!.replace(/\r?\n/g, '\r\n'))).toBe(await hashOf(before!.replace(/\r\n/g, '\n')))

    const inline = ['<script>go()</script>', '<SCRIPT type=module>go()</SCRIPT >', '<!--><script>go()</script>', '<script data-src="/a.js">go()</script>']
    for (const s of inline) expect(scan(home + s).inline, s).toHaveLength(2)
    expect(scan(`${home}<!-- <script>go()</script> -->`).inline).toHaveLength(1)
    const blocked = [
      '<b onclick="go()">', "<img src='/a.png' ONERROR=go()>", '<img src="/a.png"onerror="go()">', '<a href="javascript:go()">', '<script src="https://x.example/a.js"></script>',
      '<script src="//x.example/a.js"></script>', '<base href="/">', '<iframe src="/"></iframe>', '<form action="/">', '<link rel="stylesheet" href="https://x.example/a.css">', '<img src="https://x.example/a.png">',
    ]
    for (const s of blocked) expect(scan(home + s).blocked, s).toHaveLength(1)
  })
})

it('vite preview sends the headers of vercel.json with every answer', async () => {
  const plugin = (siteConfig(FIXTURE).plugins as (Plugin | Plugin[])[]).flat().find((p) => p.name === 'vaa-pages')!
  type Handler = (req: object, res: object, next: () => void) => void
  const used: Handler[] = []
  const server = { config: { root: '.', build: { outDir: 'dist' } }, middlewares: { use: (h: Handler) => used.push(h) } }
  await (plugin.configurePreviewServer as unknown as (s: typeof server) => Promise<void>)(server)
  const sent: Record<string, string> = {}
  let passedOn = false
  used[0]!({ url: '/nope', method: 'POST' }, { setHeader: (k: string, v: string) => (sent[k] = v) }, () => (passedOn = true))
  expect(sent).toEqual(headers())
  expect(passedOn).toBe(true)
})
