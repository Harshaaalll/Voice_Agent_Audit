// The labelling page's own logic, against the 1,291 synthetic sessions of tests/fixtures/label (made by
// scripts/make_label_cases.py; tests/unit/test_import_labels.py reads the same rows). No person answered anything here.
import { describe, expect, it, vi } from 'vitest'
import { createElement as h } from 'react'
import { renderToString } from 'react-dom/server'
import casesText from '../../../../../tests/fixtures/label/cases.jsonl?raw'
import chatsText from '../../../../../tests/fixtures/label/chats.jsonl?raw'
import metaText from '../../../../../tests/fixtures/label/chats.meta.json?raw'
import storiesText from '../../../../../evals/judges/stories-v1.jsonl?raw'
import importer from '../../../../../scripts/import_labels.py?raw'
import { chatsModule } from '../../../../build/labelChats'
import { createRng } from '../../../engine'
import { Label } from '../Label'
import { FILE_NAME, SHARE_FAILED, sharedText, shareFile } from '../SendBox'
import { ANSWERS, NOT_SURE_HELP, NO_TIME, QUESTIONS, countDone, langOf, readLabels, writeLabels, type Answer, type Chat, type QuestionId } from '../labels'
import { LabelStore, type Shelf } from '../store'
import { SETTLE_MS, TapGuard } from '../taps'

type Splice = [at: number, out: number, put: string[]]
interface Case {
  id: string
  synthetic: boolean
  family: string
  answers: string
  taps: string
  day: string
  hour: number
  edits: Splice[]
  before: string
  end: string
  keep: number | null
  want: { page: string; import: string; line: number }
  sha256: string
}

const unix = (s: string) => s.replace(/\r\n/g, '\n')
const jsonl = <T,>(text: string) => unix(text).trimEnd().split('\n').map((l) => JSON.parse(l) as T)
const CASES = jsonl<Case>(casesText)
const CHATS = jsonl<Chat>(chatsText)
const HASH = (JSON.parse(metaText) as { chats_sha256: string }).chats_sha256
const { createHash } = (await import('node:' + 'crypto')) as { createHash(n: string): { update(s: string): { digest(f: string): string } } }
const sha256 = (text: string) => createHash('sha256').update(text).digest('hex')

// ---------- the same small file builder as in make_label_cases.py; the checksum of each case proves it ----------
const WORDS: Record<string, Answer> = { y: 'yes', n: 'no', u: 'unsure' }
const SLOTS = CHATS.flatMap((c) => ['caring', 'answered'].map((q) => [c.id, q] as [string, QuestionId]))
const two = (n: number) => String(n).padStart(2, '0')
const timeOf = (c: Case, slot: number) => `${c.day}T${two(c.hour)}:${two(Math.floor(slot / 60))}:${two(slot % 60)}.000Z`
const madeOf = (c: Case) => `${c.day}T23:00:00.000Z`
/** How often each question was answered in the session. */
const changesOf = (c: Case) => tapsOf(c).reduce((n, t) => n.set(t.slot, (n.get(t.slot) ?? 0) + 1), new Map<number, number>())
const plain = (c: Case, changes = changesOf(c)): string[] => [
  `{"format":"vaa-labels-1","chats_sha256":"${HASH}","page":"1","made":"${madeOf(c)}"}`,
  ...[...c.answers].flatMap((l, i) =>
    l === '-' ? [] : [`{"chat":"${SLOTS[i]![0]}","question":"${SLOTS[i]![1]}","answer":"${WORDS[l]!}","change":${changes.get(i)!},"time":"${timeOf(c, i)}"}`],
  ),
]
const build = (c: Case): string => {
  const lines = plain(c)
  for (const [at, out, put] of c.edits) lines.splice(at, out, ...put)
  return (c.before + lines.join(c.end) + c.end).slice(0, c.keep ?? undefined)
}
const lettersOf = (answers: ReadonlyMap<string, { answer: Answer }>) =>
  SLOTS.map(([chat, q]) => answers.get(`${chat}.${q}`)?.answer).map((a) => Object.keys(WORDS).find((l) => WORDS[l] === a) ?? '-').join('')
const tapsOf = (c: Case) => [...c.taps.matchAll(/(\d+)([ynu])/g)].map((m) => ({ slot: Number(m[1]), letter: m[2]! }))

/** A phone's storage that can be full or blocked. */
class FakeShelf implements Shelf {
  kept = new Map<string, string>()
  full = false
  blocked = false
  read = (key: string) => {
    if (this.blocked) throw new Error('SecurityError')
    return this.kept.get(key) ?? null
  }
  write = (key: string, text: string) => {
    const ok = !this.full && !this.blocked
    if (ok) this.kept.set(key, text)
    return ok
  }
}
const KEY = `vaa.labels.${HASH}`

describe('the synthetic sessions', () => {
  it('are over 1,000, all different, marked, and the same bytes as in Python', () => {
    expect(CASES.length).toBeGreaterThanOrEqual(1000)
    expect(new Set(CASES.map((c) => c.sha256)).size).toBe(CASES.length)
    expect(CASES.every((c) => c.synthetic)).toBe(true)
    expect(CASES.filter((c) => sha256(build(c)) !== c.sha256).map((c) => c.id)).toEqual([])
  })

  it('tapping through a session makes exactly the file the import expects, also after changes and a reload at any tap', () => {
    const wrong = CASES.filter((c, n) => {
      const shelf = new FakeShelf()
      let now = ''
      let store = new LabelStore(CHATS, HASH, shelf, () => now)
      const taps = tapsOf(c)
      taps.forEach(({ slot, letter }, i) => {
        if (i === (n * 7) % taps.length) store = new LabelStore(CHATS, HASH, shelf, () => now) // closed and opened again
        now = timeOf(c, slot)
        store.answer(...SLOTS[slot]!, WORDS[letter]!)
      })
      now = madeOf(c)
      const again = new LabelStore(CHATS, HASH, shelf, () => now)
      const doneChats = [...c.answers.matchAll(/../g)].filter((m) => !m[0].includes('-')).length
      const same = [store, again].every((s) => s.text() === plain(c).join('\n') + '\n' && !s.notSaved && countDone(s.answers, CHATS) === doneChats)
      return !same
    })
    expect(wrong.map((c) => c.id)).toEqual([])
  }, 60_000)

  it('restore takes the good files and refuses the others at the right line', () => {
    const wrong = CASES.map((c) => {
      const got = readLabels(build(c), HASH, CHATS)
      const result = got.ok ? { page: 'ok', line: 0, letters: lettersOf(got.answers) } : { page: got.why, line: got.line, letters: c.answers }
      return { id: c.id, family: c.family, want: { page: c.want.page, line: c.want.line, letters: c.answers }, result }
    }).filter(({ want, result }) => JSON.stringify(want) !== JSON.stringify(result))
    expect(wrong).toEqual([])
  })
})

describe('saving on the phone', () => {
  it('a file restored over other answers wins where both have one, and nothing else is lost', () => {
    const good = CASES.filter((c) => c.want.page === 'ok')
    const wrong = good.filter((c, i) => {
      const mine = good[(i * 31 + 260) % good.length]!
      const shelf = new FakeShelf()
      shelf.kept.set(KEY, plain(mine).join('\n') + '\n')
      const store = new LabelStore(CHATS, HASH, shelf)
      const file = readLabels(build(c), HASH, CHATS)
      if (!file.ok) return true
      const differ = [...c.answers].filter((l, k) => l !== '-' && mine.answers[k] !== '-' && l !== mine.answers[k]).length
      if (store.different(file.answers) !== differ) return true
      store.restore(file.answers)
      const want = [...c.answers].map((l, k) => (l === '-' ? mine.answers[k] : l)).join('')
      return lettersOf(store.answers) !== want || lettersOf(new LabelStore(CHATS, HASH, shelf).answers) !== want
    })
    expect(good.length).toBeGreaterThan(600)
    expect(wrong.map((c) => c.id)).toEqual([])
  })

  it('a full phone: every failed write is noticed, nothing is lost in memory, and a later tap saves all', () => {
    const rng = createRng(77)
    const wrong = CASES.slice(0, 400).filter((c) => {
      const shelf = new FakeShelf()
      const store = new LabelStore(CHATS, HASH, shelf, () => madeOf(c))
      const taps = tapsOf(c)
      const from = Math.floor(rng() * taps.length)
      const until = from + 1 + Math.floor(rng() * (taps.length - from))
      let bad = false
      taps.forEach(({ slot, letter }, i) => {
        shelf.full = i >= from && i < until
        store.answer(...SLOTS[slot]!, WORDS[letter]!)
        bad ||= store.notSaved !== shelf.full
      })
      const onPhone = new LabelStore(CHATS, HASH, shelf).answers
      if (until < taps.length) bad ||= lettersOf(onPhone) !== c.answers
      return bad || lettersOf(store.answers) !== c.answers
    })
    expect(wrong.map((c) => c.id)).toEqual([])
  }, 30_000)

  it('unreadable text is kept until the owner gives it up', () => {
    const broken = CASES.filter((c) => c.want.page !== 'ok')
    expect(broken.length).toBeGreaterThan(500)
    for (const c of broken) {
      const shelf = new FakeShelf()
      const text = build(c)
      shelf.kept.set(KEY, text)
      const store = new LabelStore(CHATS, HASH, shelf)
      expect(store.unreadable, c.id).toBe(text)
      store.answer('c01', 'caring', 'yes')
      expect(shelf.kept.get(KEY), c.id).toBe(text)
      expect(store.notSaved, c.id).toBe(true)
      store.startNew()
      store.answer('c01', 'answered', 'no')
      expect(store.notSaved, c.id).toBe(false)
      expect(lettersOf(new LabelStore(CHATS, HASH, shelf).answers), c.id).toBe('yn' + '-'.repeat(118))
    }
  })

  it('two open tabs do not wipe out each other', () => {
    const shelf = new FakeShelf()
    const [a, b] = [new LabelStore(CHATS, HASH, shelf), new LabelStore(CHATS, HASH, shelf)]
    a.answer('c01', 'caring', 'yes')
    b.answer('c02', 'caring', 'no')
    a.answer('c03', 'caring', 'unsure')
    expect(lettersOf(new LabelStore(CHATS, HASH, shelf).answers).slice(0, 6)).toBe('y-n-u-')
  })

  it('answers of one tab that could not be saved are joined with those of another', () => {
    const shelf = new FakeShelf()
    let now = '2026-12-01T10:00:00.000Z'
    const [a, b] = [new LabelStore(CHATS, HASH, shelf, () => now), new LabelStore(CHATS, HASH, shelf, () => now)]
    shelf.full = true
    a.answer('c01', 'caring', 'yes')
    shelf.full = false
    now = '2026-12-01T10:00:01.000Z'
    b.answer('c01', 'caring', 'no')
    b.answer('c02', 'caring', 'no')
    a.answer('c03', 'caring', 'unsure')
    expect(lettersOf(new LabelStore(CHATS, HASH, shelf).answers).slice(0, 6)).toBe('n-n-u-')
  })

  it('a browser without storage says so and still keeps the answers for sending', () => {
    const blocked: Shelf = {
      read: () => {
        throw new Error('SecurityError')
      },
      write: () => false,
    }
    const store = new LabelStore(CHATS, HASH, blocked)
    expect(store.blocked).toBe(true)
    store.answer('c01', 'caring', 'yes')
    expect(store.notSaved).toBe(true)
    expect(store.text()).toContain('"chat":"c01","question":"caring","answer":"yes"')
  })

  it('a clock from another century: every answer is saved and can be read back', () => {
    const rng = createRng(2100)
    const at = (ms: number) => new Date(ms).toISOString()
    const wrong = Array.from({ length: 1000 }, (_, n) => {
      const before = rng() < 0.5
      const edge = Date.UTC(before ? 2000 : 2100, 0, 1)
      const far = Math.floor(rng() ** 8 * 8e15) // most are near the edge, some at the end of all dates
      const clock = at(Math.max(-8.64e15, Math.min(8.64e15, before ? edge - 1 - far : edge + far)))
      const shelf = new FakeShelf()
      let now = '2026-12-28T10:00:00.000Z'
      const store = new LabelStore(CHATS, HASH, shelf, () => now)
      store.answer('c01', 'caring', 'yes')
      now = clock
      store.answer('c01', 'caring', 'no')
      store.answer('c02', 'answered', 'unsure')
      const again = new LabelStore(CHATS, HASH, shelf, () => now)
      const file = readLabels(again.text(), HASH, CHATS)
      const good = !store.notSaved && again.unreadable === null && file.ok && lettersOf(file.answers).startsWith('n--u-') && file.answers.get('c02.answered')!.time === NO_TIME
      return good ? null : [n, clock]
    }).filter(Boolean)
    expect(wrong).toEqual([])
  })

  it('text that could not be read back is never saved', () => {
    const shelf = new FakeShelf()
    const store = new LabelStore(CHATS, HASH, shelf)
    store.answer('c01', 'caring', 'yes')
    const before = shelf.kept.get(KEY)
    store.answer('c01', 'caring', 'maybe' as Answer)
    expect(store.notSaved).toBe(true)
    expect(shelf.kept.get(KEY)).toBe(before)
  })

  it('the last change wins over everything saved before it, whatever the clock says', () => {
    // 1,200 seeded sessions: storage goes full or blocked and comes back, the clock jumps, the page is reloaded, and in
    // two of three sessions another tab answers other questions.
    const wrong: unknown[] = []
    for (let n = 0; n < 1200; n++) {
      const rng = createRng(9000 + n)
      const shelf = new FakeShelf()
      let clock = Date.UTC(2026, 11, 28)
      const open = () => new LabelStore(CHATS, HASH, shelf, () => new Date(clock).toISOString())
      const tabs = n % 3 ? [open(), open()] : [open()]
      const truth = new Map<number, string>()
      for (let i = 0; i < 40; i++) {
        clock += rng() < 0.2 ? Math.floor((rng() - 0.5) * 1e11) : 1000
        if (rng() < 0.2) shelf.full = !shelf.full
        if (rng() < 0.15) shelf.blocked = !shelf.blocked
        const at = rng() < 0.6 ? 0 : tabs.length - 1
        const slot = Math.floor(rng() * 6) * 2 + at
        const letter = 'ynu'[Math.floor(rng() * 3)]!
        tabs[at]!.answer(...SLOTS[slot]!, WORDS[letter]!)
        truth.set(slot, letter)
        const mine = [...truth].filter(([s]) => tabs.length === 1 || s % 2 === at)
        if (mine.some(([s, l]) => lettersOf(tabs[at]!.answers)[s] !== l)) wrong.push([n, i, 'changed back'])
        const kept = readLabels(shelf.kept.get(KEY) ?? '', HASH, CHATS)
        if (!tabs[at]!.notSaved && !(kept.ok && mine.every(([s, l]) => lettersOf(kept.answers)[s] === l))) wrong.push([n, i, 'no warning'])
        if (rng() < 0.1 && !tabs[at]!.notSaved) tabs[at] = open()
      }
    }
    expect(wrong.slice(0, 5)).toEqual([])
  }, 60_000)

  it('another tab that changed the same answer later wins, also after the clock moved back', () => {
    const shelf = new FakeShelf()
    let now = '2026-12-01T10:00:00.000Z'
    const [a, b] = [new LabelStore(CHATS, HASH, shelf, () => now), new LabelStore(CHATS, HASH, shelf, () => now)]
    a.answer('c01', 'caring', 'yes')
    now = '2026-12-01T09:00:00.000Z'
    b.answer('c01', 'caring', 'no')
    a.answer('c02', 'caring', 'unsure')
    expect(lettersOf(new LabelStore(CHATS, HASH, shelf).answers).slice(0, 4)).toBe('n-u-')
  })

  it('two unsaved changes in one tab do not count more than a later one in another', () => {
    const shelf = new FakeShelf()
    let now = '2026-12-01T10:00:00.000Z'
    const [a, b] = [new LabelStore(CHATS, HASH, shelf, () => now), new LabelStore(CHATS, HASH, shelf, () => now)]
    shelf.full = true
    a.answer('c01', 'caring', 'yes')
    a.answer('c01', 'caring', 'unsure')
    now = '2026-12-01T10:00:01.000Z'
    b.answer('c01', 'caring', 'no')
    shelf.full = false
    a.answer('c02', 'caring', 'yes')
    b.answer('c03', 'caring', 'yes')
    a.look()
    expect([a, b].map((s) => lettersOf(s.answers).slice(0, 6))).toEqual(['n-y-y-', 'n-y-y-'])
  })

  it('an older file restored on a full phone stays when another tab saves', () => {
    const shelf = new FakeShelf()
    let now = '2026-12-01T12:00:00.000Z'
    const [a, b] = [new LabelStore(CHATS, HASH, shelf, () => now), new LabelStore(CHATS, HASH, shelf, () => now)]
    a.answer('c01', 'caring', 'yes')
    shelf.full = true
    a.restore(new Map([['c01.caring', { answer: 'no', change: 1, time: '2026-11-01T12:00:00.000Z' }]]))
    expect(a.notSaved).toBe(true)
    shelf.full = false
    now = '2026-12-01T12:01:00.000Z'
    b.answer('c02', 'caring', 'yes')
    a.look()
    expect([lettersOf(a.answers).slice(0, 4), a.notSaved]).toEqual(['n-y-', true])
    a.answer('c03', 'caring', 'yes')
    expect([lettersOf(new LabelStore(CHATS, HASH, shelf).answers).slice(0, 6), a.notSaved]).toEqual(['n-y-y-', false])
  })

  it('answers for other chats have another place', () => {
    const shelf = new FakeShelf()
    new LabelStore(CHATS, HASH, shelf).answer('c01', 'caring', 'yes')
    expect(new LabelStore(CHATS, 'f'.repeat(64), shelf).answers.size).toBe(0)
  })

  it('a day that does not exist is not a time', () => {
    for (const bad of ['2026-02-30T10:00:00.000Z', '2026-12-01T24:00:00.000Z', '2026-12-01T10:60:00.000Z']) expect(readLabels(writeLabels(new Map(), HASH, CHATS, bad), HASH, CHATS)).toMatchObject({ why: 'bad_head' })
  })
})

describe('a double tap', () => {
  it('does nothing on the screen that just opened; later taps and the keyboard do', () => {
    const rng = createRng(500)
    for (let n = 0; n < 1000; n++) {
      const guard = new TapGuard()
      const opened = 1000 + rng() * 1e6
      const began = opened + (rng() - 0.3) * 2 * SETTLE_MS
      const timeStamp = Math.max(began, opened) + rng() * 1000 // the finger may stay down for long
      guard.opened(opened)
      expect(guard.tooSoon({ detail: 0, timeStamp: opened + 1 })).toBe(false)
      guard.down(began)
      expect(guard.tooSoon({ detail: 1 + (n % 2), timeStamp })).toBe(began < opened + SETTLE_MS)
    }
  })
  it('a finger that was scrolling, and a click without any finger, do not count as the start', () => {
    const guard = new TapGuard()
    guard.down(10)
    guard.opened(20)
    guard.down(null)
    expect(guard.tooSoon({ detail: 1, timeStamp: 20 + SETTLE_MS })).toBe(false)
    expect(guard.tooSoon({ detail: 1, timeStamp: 19 + SETTLE_MS })).toBe(true)
    expect(new TapGuard().tooSoon({ detail: 1, timeStamp: 0 })).toBe(false)
  })
})

describe('sending', () => {
  const file = new File(['x'], FILE_NAME, { type: 'text/plain' })
  const failing = (name: string) => ({ canShare: () => true, share: () => Promise.reject(Object.assign(new Error(), { name })) })
  it('says what happened, and nothing when the owner cancels', async () => {
    const share = vi.fn(() => Promise.resolve())
    expect(await shareFile(file, true, { canShare: () => true, share })).toBe('Shared. Check that the file arrived. Your answers are still on this phone.')
    expect(share).toHaveBeenCalledWith({ files: [file] })
    expect(await shareFile(file, false, { canShare: () => true, share })).toBe(sharedText(false))
    expect(sharedText(false)).not.toContain('still on this phone')
    expect(await shareFile(file, true, failing('AbortError'))).toBe('')
    for (const nav of [failing('NotAllowedError'), {}, { share }, { share, canShare: () => false }]) expect(await shareFile(file, true, nav)).toBe(SHARE_FAILED)
    expect(share).toHaveBeenCalledTimes(2)
  })
})

describe('what the page shows', () => {
  const unescape = (s: string) => s.replace(/<!-- -->/g, '').replace(/&quot;/g, '"').replace(/&#x27;/g, "'").replace(/&amp;/g, '&')
  const page = (shelf: Shelf, first?: 'start' | 'finish' | number) => unescape(renderToString(h(Label, { chats: CHATS, hash: HASH, shelf, first })))
  const withAnswers = (letters: string) => {
    const c = { ...CASES[0]!, answers: letters.padEnd(120, '-') }
    const shelf = new FakeShelf()
    shelf.kept.set(KEY, plain(c).join('\n') + '\n')
    return shelf
  }

  it('start: the wording, and Go on once something is answered', () => {
    const html = page(new FakeShelf())
    expect(html).toContain('60 chats, 2 questions each. Stop anytime. Use this same phone and browser.')
    expect(html).toContain('For the project owner. Made-up customers, real bot replies. Nothing is sent by itself.')
    expect(html).toMatch(/>Start<\/button>/)
    expect(html).not.toContain('Send so far')
    const later = page(withAnswers('yny'))
    expect(later).toMatch(/>Go on<\/button>/)
    expect(later).toContain('1 of 60 chats done.')
    for (const b of ['Send so far', 'Download', 'Copy as text', 'Restore from a file or pasted text']) expect(later).toContain(b)
  })

  it('a chat: both questions with their fixed help, native radios, nothing chosen before', () => {
    const html = page(new FakeShelf(), 12)
    expect(html).toContain('Chat 13 of 60')
    expect(QUESTIONS.map((q) => q.text)).toEqual(['Was the bot polite and caring?', 'Did it answer what the customer said?'])
    for (const q of QUESTIONS) expect(html).toContain(`${q.help}<br/>${NOT_SURE_HELP}`)
    expect(html.match(/type="radio"/g)).toHaveLength(6)
    expect(html).not.toMatch(/checked=""/)
    for (const t of CHATS[12]!.turns) expect(html).toContain(t.text)
    const answered = page(withAnswers('nu'), 0)
    expect([...answered.matchAll(/<input[^>]*checked=""[^>]*>/g)].map((m) => /value="(\w+)"/.exec(m[0])![1])).toEqual(['no', 'unsure'])
  })

  it('finish and unreadable answers', () => {
    expect(page(withAnswers('y'.repeat(120)), 'finish')).toContain('Send my answers')
    const shelf = new FakeShelf()
    shelf.kept.set(KEY, 'garbage')
    const html = page(shelf)
    expect(html).toContain('cannot be read. They are still there.')
    expect(html).not.toMatch(/>(Start|Go on)<\/button>/)
  })

  it('never names a bot, a rule or a result', () => {
    const own = [new FakeShelf(), withAnswers('yn')].flatMap((s) => ['start' as const, 'finish' as const, 3].map((at) => page(s, at))).join('\n')
    expect(own).not.toMatch(/qwen|gemini|google|ollama|\bmodel\b|\brules?\b|verdict|hinglish|\bhard\b/i)
  })

  it('page and import ask the same questions', () => {
    for (const q of QUESTIONS) expect(importer).toContain(`"${q.id}": "${q.text}"`)
    expect(importer).toContain(`ANSWERS = (${ANSWERS.map((a) => `"${a.id}"`).join(', ')})`)
  })

  it('Hinglish lines get lang="hi-Latn": right for all 60 callers of the stories', () => {
    const stories = jsonl<{ id: string; language: string; lines: string[] }>(storiesText)
    const wrong = stories.filter((s) => s.lines.some((l) => langOf(l)) !== (s.language === 'hinglish'))
    expect(wrong.map((s) => s.id)).toEqual([])
    expect(langOf('The main reason is the main office.')).toBeUndefined()
    expect(langOf('नमस्ते')).toBe('hi')
  })
})

describe('the chats in the build', () => {
  const change = (more: object) => JSON.stringify({ ...(JSON.parse(metaText) as object), ...more })
  const chats = unix(chatsText)
  it('carries the checksum of the meta file, also when Git gave the file Windows line ends', () => {
    expect(chatsModule(chats, metaText, sha256, true)).toContain(`export const HASH = "${HASH}"`)
    expect(chatsModule(chats.replace(/\n/g, '\r\n'), metaText, sha256, true)).toBe(chatsModule(chats, metaText, sha256, true))
  })
  it('stops for changed chats, test chats, and anything that is not blind', () => {
    expect(() => chatsModule(chats.replace('TEST', 'TEXT'), metaText, sha256, true)).toThrow(/were changed/)
    expect(() => chatsModule(chats, metaText, sha256)).toThrow(/must never be published/)
    expect(() => chatsModule(chats, '{', sha256, true)).toThrow(/meta file/)
    expect(() => chatsModule(chats, change({ counts: { chats: 59 } }), sha256, true)).toThrow(/not as many/)
    for (const [from, to] of [['"id": "c01"', '"id": "c01", "model": "x"'], ['"speaker": "bot"', '"speaker": "bot", "story": "s01"'], ['"c02"', '"c01"'], ['"speaker": "bot"', '"speaker": "agent"']] as const) {
      const bad = chats.replace(from, to)
      expect(() => chatsModule(bad, change({ chats_sha256: sha256(bad) }), sha256, true), to).toThrow(/not a chat with only an id/)
    }
  })
  it('stops for a chat that names a model or its maker, and says only which chat', () => {
    const names = ['qwen', 'Alibaba', 'GEMINI', 'Google', 'oLLama', 'Qwen3:1.7b', 'gemini-3.5-flash-lite', 'www.google.com']
    const lines = chats.trimEnd().split('\n')
    lines.forEach((line, i) => {
      const chat = JSON.parse(line) as Chat
      const turn = i % chat.turns.length
      for (const name of names) {
        const turns = chat.turns.map((t, k) => (k === turn ? { ...t, text: `${t.text} I am ${name}.` } : t))
        const bad = lines.map((l, k) => (k === i ? JSON.stringify({ id: chat.id, turns }) : l)).join('\n') + '\n'
        const make = () => chatsModule(bad, change({ chats_sha256: sha256(bad) }), sha256, true)
        expect(make).toThrow(`Not blind: these chats for /label name a model or its maker: ${chat.id}. Decide what to do with them before publishing.`)
      }
    })
  })
})
