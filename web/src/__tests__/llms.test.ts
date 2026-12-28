// public/llms.txt, the short description for AI search (llmstxt.org).
import { describe, expect, it } from 'vitest'
import { SITE } from '../../build/pages'
import { ROUTES } from '../app/routes'

const raw = import.meta.glob(['../../public/llms.txt', '../../../README.md', '../../../reports/**/*.md'], { query: '?raw', import: 'default', eager: true }) as Record<string, string>
const text = (raw['../../public/llms.txt'] ?? '').replace(/\r\n/g, '\n')
const REPO = 'https://github.com/Harshaaalll/Voice_Agent_Audit'

describe('llms.txt', () => {
  it('has the llmstxt.org form: one title, a summary, then sections of links', () => {
    expect(text).toMatch(/^# Voice Agent Audit\n\n> \S/)
    expect(text.match(/^# /gm)).toHaveLength(1)
    const sections = text.split(/^## /m).slice(1)
    expect(sections.map((s) => s.split('\n')[0])).toEqual(['Pages', 'Code and results'])
    for (const s of sections) for (const line of s.trim().split('\n').slice(2)) expect(line).toMatch(/^- \[[^\]]+\]\(https:\/\/[^)\s]+\): \S/)
  })
  it('lists exactly the pages of routes.ts, with their descriptions, and not the hidden one', () => {
    const pages = text.split('## Pages\n\n')[1]!.split('\n\n')[0]!.split('\n')
    expect(pages.slice(0, -1)).toEqual(ROUTES.map((r) => `- [${r.label}](${SITE}${r.path}): ${r.description}`))
    expect(pages.at(-1)).toContain(`(${SITE}/privacy.html)`)
    expect(text).not.toMatch(/\/label|label chats/i)
  })
  it('says the limits, and has no number that could go stale', () => {
    for (const s of ['rule-based', 'synthetic', 'No real customers', 'Text only']) expect(text).toContain(s)
    expect(text.replace(/\]\([^)]*\)/g, '')).not.toMatch(/\d/)
  })
  it('links only to files that exist in the repo', () => {
    const files = [...text.matchAll(/blob\/main\/([^)]+)\)/g)].map((m) => m[1]!)
    expect(files.length).toBeGreaterThan(1)
    for (const f of files) expect(Object.keys(raw), f).toContain(`../../../${f}`)
    expect(text).toContain(`(${REPO})`)
  })
})
