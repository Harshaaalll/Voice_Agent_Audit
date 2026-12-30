// The go-live checklist. SYNTHETIC: every answer is drawn from a fixed seed. How many answers are yes, no and not sure
// is picked first, so the right counts are known before the page's code runs.
import { describe, expect, it } from 'vitest'
import { createElement as h } from 'react'
import { renderToString } from 'react-dom/server'
import { createRng, pick } from '../../../engine'
import { Checklist } from '../Checklist'
import { ANSWERS, GROUPS, QUESTIONS, summary, type Answer, type Answers, type QuestionId } from '../questions'
import { CheckStore, KEY, readAnswers, writeAnswers, type Shelf } from '../store'

const IDS = QUESTIONS.map((q) => q.id)
const rng = createRng(20261229)
const int = (n: number) => Math.floor(rng() * n)
const shuffled = <T,>(xs: readonly T[]): T[] => {
  const out = [...xs]
  for (let i = out.length - 1; i > 0; i--) {
    const j = int(i + 1)
    ;[out[i], out[j]] = [out[j]!, out[i]!]
  }
  return out
}

interface Case {
  answers: Answers
  answered: number
  work: number
}
const CASES: Case[] = (() => {
  const out = new Map<string, Case>()
  while (out.size < 1500) {
    const answered = int(13)
    const yes = int(answered + 1)
    const no = int(answered - yes + 1)
    const ids = shuffled(IDS).slice(0, answered)
    const answers = Object.fromEntries(ids.map((id, i) => [id, i < yes ? 'yes' : i < yes + no ? 'no' : 'unsure'])) as Answers
    out.set(IDS.map((id) => answers[id] ?? '-').join(), { answers, answered, work: answered - yes })
  }
  return [...out.values()]
})()

class FakeShelf implements Shelf {
  text: string | null = null
  blocked = false
  full = false
  read = (key: string) => {
    expect(key).toBe(KEY)
    if (this.blocked) throw new Error('blocked')
    return this.text
  }
  write = (_key: string, text: string) => {
    if (this.blocked || this.full) return false
    this.text = text
    return true
  }
}
const holding = (text: string | null) => Object.assign(new FakeShelf(), { text })
const reloaded = (shelf: FakeShelf) => new CheckStore(shelf).answers
const tapAll = (store: CheckStore, answers: Answers) => {
  for (const id of shuffled(IDS)) if (answers[id]) store.answer(id, answers[id])
}
const page = (shelf: Shelf) => renderToString(h(Checklist, { shelf })).replace(/<!-- -->/g, '')
const ALL_YES = Object.fromEntries(IDS.map((id) => [id, 'yes'])) as Answers

describe('1,500 distinct seeded answer states', () => {
  it('are distinct, and none, some and all questions answered are all there', () => {
    expect(new Set(CASES.map((c) => writeAnswers(Object.fromEntries(IDS.map((id) => [id, c.answers[id]]))))).size).toBe(1500)
    for (let n = 0; n <= 12; n++) expect(CASES.some((c) => c.answered === n), String(n)).toBe(true)
  })
  it('the summary counts them right', () => {
    const wrong = CASES.filter(({ answers, answered, work }) => {
      const tail = answered === 12 && work === 0 ? 'none marked as needing work' : `${work} ${work === 1 ? 'needs' : 'need'} work`
      return summary(answers) !== `${answered} of 12 answered · ${tail}`
    })
    expect(wrong).toEqual([])
  })
  it('come back the same after a reload, tapped in any order and changed on the way', () => {
    for (const { answers } of CASES) {
      const shelf = new FakeShelf()
      const store = new CheckStore(shelf)
      for (const id of IDS) if (answers[id] && rng() < 0.3) store.answer(id, pick(rng, ANSWERS).id)
      tapAll(store, answers)
      expect(store.notSaved).toBe(false)
      expect(store.answers).toEqual(answers)
      expect(reloaded(shelf)).toEqual(answers)
    }
  })
  it('stay on the page when the storage is full or blocked, and the page knows', () => {
    for (const [i, { answers, answered }] of CASES.entries()) {
      const shelf: FakeShelf = Object.assign(new FakeShelf(), i % 2 ? { full: true } : { blocked: true })
      const store = new CheckStore(shelf)
      tapAll(store, answers)
      expect([store.answers, store.notSaved, shelf.text]).toEqual([answers, answered > 0, null])
      // there is room again: one more tap saves them all
      Object.assign(shelf, { full: false, blocked: false })
      store.answer('laws', 'no')
      expect(store.notSaved).toBe(false)
      expect(reloaded(shelf)).toEqual({ ...answers, laws: 'no' })
    }
  })
  it('cut-off or changed saved text never crashes, and never gives an answer that was not there', () => {
    for (const { answers } of CASES) {
      const text = writeAnswers(answers)
      const at = int(text.length)
      for (const bad of [text.slice(0, at), text.slice(0, at) + pick(rng, ['"', '{', '0', ',', '\0', 'x']) + text.slice(at + 1)]) {
        const store = new CheckStore(holding(bad))
        for (const id of IDS) if (store.answers[id]) expect(store.answers[id]).toBe(answers[id])
        store.answer('noise', 'unsure')
        expect([store.unreadable, store.notSaved, store.answers.noise]).toEqual([false, false, 'unsure'])
      }
    }
  })
})

describe('saved text that is not ours', () => {
  it('is not read, stays until the next answer, and is then replaced', () => {
    for (const text of ['', 'null', '[]', '1', '"yes"', '{}', '{"v":1}', '{"v":2,"answers":{"laws":"yes"}}', '{"answers":{"laws":"yes"}}', '{"v":1,"answers":[]}', '{"v":1,"answers":null}', '{', '['.repeat(100_000)]) {
      const shelf = holding(text)
      const store = new CheckStore(shelf)
      expect([store.answers, store.unreadable, shelf.text], text.slice(0, 40)).toEqual([{}, true, text])
      expect(page(shelf)).toContain('cannot be read')
      store.answer('laws', 'yes')
      expect([reloaded(shelf), store.unreadable]).toEqual([{ laws: 'yes' }, false])
    }
  })
  it('unknown questions and answers are left out, the others are kept', () => {
    expect(readAnswers('{"v":1,"answers":{"laws":"no","old-question":"yes","noise":"maybe","speed":1,"__proto__":{"person":"yes"},"constructor":"yes"}}')).toEqual({ laws: 'no' })
  })
})

describe('two open tabs', () => {
  it('1,000 seeded mixes of taps and clears: the last tap on each question wins and nothing is lost', () => {
    const seen = new Set<string>()
    for (let run = 0; run < 1000; run++) {
      const shelf = new FakeShelf()
      const tabs = [new CheckStore(shelf), new CheckStore(shelf)]
      let want: Answers = {}
      const log: string[] = []
      for (let i = 0; i < 25; i++) {
        const tab = int(2)
        if (rng() < 0.04) {
          tabs[tab]!.clear()
          want = {}
          log.push(`${tab} clear`)
        } else {
          const id = pick(rng, IDS)
          const answer: Answer = pick(rng, ANSWERS).id
          tabs[tab]!.answer(id, answer)
          want = { ...want, [id]: answer }
          log.push(`${tab} ${id} ${answer}`)
        }
        if (rng() < 0.3) tabs[int(2)]!.look() // the browser tells a tab about the change, sooner or later
      }
      seen.add(log.join())
      for (const tab of tabs) tab.look()
      expect([tabs[0]!.answers, tabs[1]!.answers, reloaded(shelf)], log.join()).toEqual([want, want, want])
    }
    expect(seen.size).toBe(1000)
  })
  it('an answer that could not be saved stays, unless the other tab answered the same question later', () => {
    const shelf = new FakeShelf()
    const [a, b] = [new CheckStore(shelf), new CheckStore(shelf)]
    shelf.full = true
    a.answer('laws', 'no')
    a.answer('noise', 'no')
    shelf.full = false
    b.answer('laws', 'yes')
    a.look()
    expect([a.answers, a.notSaved]).toEqual([{ laws: 'yes', noise: 'no' }, true])
    a.answer('speed', 'yes')
    expect([reloaded(shelf), a.notSaved]).toEqual([{ laws: 'yes', noise: 'no', speed: 'yes' }, false])
  })
  it('an answer given while the browser blocked reading is newer than what was saved', () => {
    const shelf = holding(writeAnswers({ laws: 'yes', noise: 'yes' }))
    shelf.blocked = true
    const store = new CheckStore(shelf)
    store.answer('laws', 'no')
    shelf.blocked = false
    store.look()
    expect(store.answers).toEqual({ laws: 'no', noise: 'yes' })
  })
  it('text that turns unreadable or is wiped by something else does not take the answers off the page', () => {
    for (const text of ['junk', null]) {
      const shelf = new FakeShelf()
      const store = new CheckStore(shelf)
      store.answer('laws', 'no')
      shelf.text = text
      store.look()
      expect(store.answers).toEqual({ laws: 'no' })
      store.answer('noise', 'yes')
      expect(reloaded(shelf)).toEqual({ laws: 'no', noise: 'yes' })
    }
  })
})

describe('clear and undo', () => {
  it('clearing is saved, and undo brings back every one of the 1,500 states', () => {
    for (const { answers, answered } of CASES) {
      if (!answered) continue
      const shelf = holding(writeAnswers(answers))
      const store = new CheckStore(shelf)
      store.clear()
      expect([store.answers, store.canUndo, reloaded(shelf)]).toEqual([{}, true, {}])
      store.undoClear()
      expect([store.answers, store.canUndo, reloaded(shelf)]).toEqual([answers, false, answers])
    }
  })
  it('a new answer ends the undo; one from another tab is not written over by it', () => {
    const shelf = holding(writeAnswers({ laws: 'yes', noise: 'yes' }))
    const [a, b] = [new CheckStore(shelf), new CheckStore(shelf)]
    a.clear()
    b.answer('laws', 'no')
    a.undoClear()
    expect(reloaded(shelf)).toEqual({ laws: 'no', noise: 'yes' })
    a.clear()
    a.answer('laws', 'yes')
    expect(a.canUndo).toBe(false)
  })
  it('works on the page when nothing can be saved', () => {
    const shelf = holding(writeAnswers({ laws: 'yes' }))
    const store = new CheckStore(shelf)
    shelf.full = true
    store.clear()
    expect([store.answers, store.notSaved]).toEqual([{}, true])
    store.undoClear()
    expect(store.answers).toEqual({ laws: 'yes' })
  })
})

describe('the page', () => {
  const NOTHING_PROVED = 'Answering all 12 does not prove the bot is safe.'

  it('has 12 questions in 4 groups of 3, one sentence each', () => {
    expect(GROUPS.map((g) => [g.title, g.questions.length])).toEqual([['Before it saves anything', 3], ['Keeping people safe', 3], ['On a real phone line', 3], ['After it goes live', 3]])
    expect(new Set(IDS).size).toBe(12)
    for (const q of QUESTIONS) expect(q.text).toMatch(/^[A-Z][^.?!]+\?$/)
  })
  it('the ids stay: answers saved in browsers are found by them', () => {
    expect(IDS).toEqual(['read-back', 'cut-in', 'really-done', 'who-first', 'person', 'laws', 'noise', 'speed', 'stops', 'stop-button', 'read-calls', 'ai-down'])
  })
  it('each question is a named group of three real radio buttons, so the keyboard works by itself', () => {
    const out = page(new FakeShelf())
    const sets = [...out.matchAll(/<fieldset[^>]*aria-describedby="([^"]+)"[^>]*>(.*?)<\/fieldset>/gs)]
    expect(sets).toHaveLength(12)
    const names = sets.map(([, how, inside], i) => {
      expect(inside).toMatch(new RegExp(`^<legend>${QUESTIONS[i]!.text.replace('?', '\\?')}</legend>`))
      expect(inside).toContain(`<p id="${how}"`)
      const radios = [...inside!.matchAll(/<label><input type="radio" name="([^"]+)" value="([^"]+)"\/><span><i aria-hidden="true">.<\/i>([^<]+)<\/span><\/label>/g)]
      expect(radios.map((r) => [r[2], r[3]])).toEqual([['yes', 'Yes'], ['no', 'No'], ['unsure', 'Not sure']])
      expect(new Set(radios.map((r) => r[1])).size).toBe(1)
      return radios[0]![1]
    })
    expect(new Set(names).size).toBe(12)
    expect(out).not.toMatch(/tabindex="[1-9]/i)
  })
  it('shows the saved answers, the counts and the clear button', () => {
    const out = page(holding(writeAnswers({ 'read-back': 'no', 'cut-in': 'unsure', 'really-done': 'yes', 'who-first': 'yes' })))
    expect(out).toContain('4 of 12 answered · 2 need work')
    expect([...out.matchAll(/name="check-([\w-]+)" value="(\w+)" checked=""|name="check-([\w-]+)" checked="" value="(\w+)"/g)].map((m) => `${m[1] ?? m[3]} ${m[2] ?? m[4]}`)).toEqual(['read-back no', 'cut-in unsure', 'really-done yes', 'who-first yes'])
    expect(out).toContain('Clear answers')
    expect(page(new FakeShelf())).not.toContain('Clear answers')
    expect(page(new FakeShelf())).toContain('0 of 12 answered · 0 need work')
  })
  it('gives no verdict, also at 12 times Yes', () => {
    const out = page(holding(writeAnswers(ALL_YES)))
    expect(out).toContain('12 of 12 answered · none marked as needing work')
    for (const { answers } of [...CASES.slice(0, 50), { answers: ALL_YES }]) {
      const t = page(holding(writeAnswers(answers)))
      expect(t).toContain(NOTHING_PROVED)
      expect(t.replace(NOTHING_PROVED, '').replace('Keeping people safe', '').replace(/<[^>]+>/g, '\n')).not.toMatch(/\bready\b|\bsafe\b|%|percent|score|passed/i)
    }
  })
  it('says so when answers cannot be saved, and then does not say they stay', () => {
    const blocked = page(Object.assign(new FakeShelf(), { blocked: true }))
    expect(blocked).toMatch(/role="alert"[^>]*>This browser does not let the page save\./)
    expect(blocked).not.toContain('Your answers stay in this browser')
    expect(page(new FakeShelf())).toContain('Your answers stay in this browser')
    expect(page(new FakeShelf())).not.toContain('role="alert"')
  })
  it('the count is not announced when the page opens', () => {
    expect(page(holding(writeAnswers(ALL_YES)))).toMatch(/role="status"><\/p>/)
  })
  it('names Unio without a link, and says that it is not legal advice', () => {
    const out = page(new FakeShelf())
    expect(out).toContain('Inspired by Unio’s public list for voice agents. The questions and wording here are our own.')
    expect(out).toContain('This page is not legal advice.')
    expect(out).not.toMatch(/href="[^"]*unio/i)
  })
})

describe('what our tests cover', () => {
  const files = import.meta.glob(['../../../../../README.md', '../../../../../evals/scenarios/seed/*.json', '../../../../../src/vaa/cli.py'], { query: '?raw', import: 'default', eager: true }) as Record<string, string>
  const readme = files['../../../../../README.md']!
  const slug = (title: string) => title.toLowerCase().replace(/[^\w\- ]/g, '').replace(/ /g, '-')
  const section = (anchor: string) => readme.split(/^## /m).find((s) => slug(s.split(/\r?\n/)[0]!) === anchor)

  it('a question links to a test or says that only the reader can check', () => {
    const tested: QuestionId[] = ['read-back', 'cut-in', 'really-done', 'who-first', 'person']
    expect(QUESTIONS.filter((q) => q.test).map((q) => q.id)).toEqual(tested)
    const out = page(new FakeShelf())
    expect(out.match(/You can test this: /g)).toHaveLength(5)
    expect(out.match(/Only you can check this\./g)).toHaveLength(7)
  })
  it('every link goes to the README section that names the command', () => {
    const command: Record<string, string> = { 'read-back test': 'test-readback', 'interruption test': 'test-interrupt', '12 fake calls': 'test-agent' }
    for (const { test } of QUESTIONS) {
      if (!test) continue
      const [address, anchor] = test.href.split('#')
      expect(address).toBe('https://github.com/Harshaaalll/Voice_Agent_Audit/blob/main/README.md')
      expect(section(anchor!), test.name).toContain(`vaa ${command[test.name]!}`)
      expect(files['../../../../../src/vaa/cli.py']).toContain(`args[:1] == ["${command[test.name]!}"]`)
    }
  })
  it('the customer asks for a person in as many of the 12 calls as the page says', () => {
    const calls = Object.entries(files).filter(([f]) => f.includes('/seed/')).map(([, s]) => JSON.parse(s) as { expectedFinalState: { transfer?: object } })
    expect(calls).toHaveLength(12)
    const asked = calls.filter((c) => c.expectedFinalState.transfer).length
    expect(QUESTIONS.find((q) => q.id === 'person')!.note).toBe(`The customer asks for a person in ${asked} of them.`)
  })
})
