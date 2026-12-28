// Builds the whole site (in memory) with the made-up chats of the tests: where do the chats end up?
import { describe, expect, it } from 'vitest'
import { build, mergeConfig, type Rollup } from 'vite'
import { siteConfig } from '../../vite.config'
import { FIXTURE } from './label-fixture.config'

const make = (config: ReturnType<typeof siteConfig>) =>
  build(mergeConfig(config, { configFile: false, logLevel: 'silent', build: { write: false } })) as Promise<Rollup.RollupOutput>

describe('the built site', () => {
  it('only /label loads the chats, and only its own file says noindex', async () => {
    const { output } = await make(siteConfig(FIXTURE))
    const chunks = output.filter((o) => o.type === 'chunk')
    const withChats = chunks.filter((c) => c.code.includes('TEST bot line') || c.code.includes('TEST customer line'))
    expect(withChats).toHaveLength(1)
    const [label] = withChats
    expect(label!.isEntry).toBe(false)
    for (const c of chunks) expect(c.imports, `${c.fileName} loads it at once`).not.toContain(label!.fileName)
    expect(chunks.filter((c) => c.dynamicImports.includes(label!.fileName)).every((c) => c.isEntry)).toBe(true)

    const text = (name: string) => {
      const file = output.find((o) => o.fileName === name)
      return file?.type === 'asset' ? String(file.source) : ''
    }
    expect(text('label/index.html')).toContain('<meta name="robots" content="noindex" />')
    expect(text('label/index.html')).toContain('<title>Label chats · Voice Agent Audit</title>')
    for (const name of ['index.html', 'rules/index.html', 'monitor/index.html']) expect(text(name)).toMatch(/^(?![\s\S]*noindex)[\s\S]*<title>/)
    for (const o of output) if (o.type === 'asset' && /\.(html|xml)$/.test(o.fileName)) expect(String(o.source), o.fileName).not.toContain(label!.fileName)
    expect(text('sitemap.xml')).not.toContain('/label')
  }, 60_000)

  it('stops with a plain message when the chats are missing', async () => {
    await expect(make(siteConfig({ ...FIXTURE, chats: '../tests/fixtures/label/nothing.jsonl' }))).rejects.toThrow(
      'The chats for /label are missing: no tests/fixtures/label/nothing.jsonl. Make them with scripts/make_label_chats.py.',
    )
  }, 60_000)
})

describe('the hidden page', () => {
  it('has an address and is in no list', async () => {
    const { ALL_ROUTES, ROUTES, matchPath, pageOf } = await import('../app/routes')
    expect(matchPath('/label')).toBe('label')
    expect(matchPath('/label/')).toBe('label')
    expect(matchPath('/Label')).toBeNull()
    expect(pageOf('label')).toMatchObject({ hidden: true })
    expect(ROUTES.some((r) => 'hidden' in r)).toBe(false)
    expect(ALL_ROUTES).toHaveLength(ROUTES.length + 1)
    const { createElement: h } = await import('react')
    const { renderToString } = await import('react-dom/server')
    const { Footer, Header } = await import('../app/Header')
    const { NotFound } = await import('../app/NotFound')
    const all = [h(Header, { route: 'label', theme: 'dark', live: false, onTheme: () => {}, onSettings: () => {} }), h(Footer), h(NotFound, { path: '/x' })]
    expect(all.map((e) => renderToString(e)).join('')).not.toContain('href="/label"')
  })
})
