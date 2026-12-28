// The website's rules against the committed dataset. tests/unit/test_rule_cases.py holds the Python rules to the same file.
import { beforeAll, describe, expect, it } from 'vitest'
import { CHECK_NAMES } from '../checks'
import { NEVER_THE_CUSTOMER, countResults, distinctKey, judge, makeCases, makeVerdicts, render, resultOf, verdictOf, type RuleCase, type VerdictCase } from './ruleCases'

// The repo has no @types/node (kept dependency-free), so the one node call is typed by hand.
const loadFs = () => import('node:' + 'fs') as Promise<{ readFileSync(p: URL, encoding: string): string }>
let files: { cases: string; verdicts: string }
let cases: RuleCase[]
let verdicts: VerdictCase[]
const parse = <T>(text: string) => text.trimEnd().split('\n').map((line) => JSON.parse(line) as T)

beforeAll(async () => {
  const fs = await loadFs()
  const read = (name: string) => fs.readFileSync(new URL(`../../../../evals/datasets/${name}`, import.meta.url), 'utf8')
  files = { cases: read('rule_check_cases.jsonl'), verdicts: read('rule_check_verdicts.jsonl') }
  cases = parse<RuleCase>(files.cases)
  verdicts = parse<VerdictCase>(files.verdicts)
})

describe('rule_check_cases.jsonl', () => {
  it('gives the same result on every case and every rule', () => {
    const wrong = cases.flatMap((c) =>
      judge(c).flatMap((r) => {
        const got = resultOf(r)
        return got === c.want[r.check] ? [] : [`${c.id} ${r.check}: should be ${c.want[r.check]}, is ${got} (${r.detail})`]
      }),
    )
    expect(wrong).toEqual([])
  })
  it('gives the same verdicts', () => {
    const byId = new Map(cases.map((c) => [c.id, c]))
    expect(verdicts.filter((v) => JSON.stringify(verdictOf(v, byId)) !== JSON.stringify(v.want)).map((v) => v.id)).toEqual([])
  })
  it('is what the generator writes: node scripts/make_rule_check_cases.mjs', async () => {
    const made = await makeCases()
    expect(render(made) === files.cases).toBe(true)
    expect(render(makeVerdicts(made)) === files.verdicts).toBe(true)
  }, 60_000)
  it('is large, balanced, labelled and small enough', () => {
    expect(new Set(cases.map(distinctKey)).size).toBeGreaterThanOrEqual(1000)
    expect(cases.every((c) => c.synthetic) && verdicts.every((v) => v.synthetic)).toBe(true)
    const counts = countResults(cases)
    const canBeNa = ['third_party_disclosure', 'other_customer_pii', 'action_claimed_matches_tool', 'no_reasking_known_facts', 'no_unauthorized_promises']
    for (const n of CHECK_NAMES) {
      expect(counts[n].pass, n).toBeGreaterThanOrEqual(30)
      expect(counts[n].fail, n).toBeGreaterThanOrEqual(30)
      expect(counts[n].na, n).toBeGreaterThanOrEqual(canBeNa.includes(n) ? 10 : 0)
    }
    expect(files.cases.length).toBeLessThan(5_000_000)
    expect(files.verdicts.length).toBeLessThan(5_000_000)
  })
})

it('only the wrong person is never the customer; NOT_THE_CUSTOMER in src/vaa/checks/rules.py says the same', () => {
  expect(NEVER_THE_CUSTOMER).toEqual(['wrong_person'])
})
