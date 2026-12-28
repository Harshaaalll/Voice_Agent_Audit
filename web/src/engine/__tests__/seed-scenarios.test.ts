// The files `vaa test-agent` reads (evals/scenarios/seed) are the website's seed scenarios.
import { expect, it } from 'vitest'
import { getScenario } from '../scenarios'

// The repo has no @types/node (kept dependency-free), so the node calls are typed by hand.
const loadFs = () => import('node:' + 'fs') as Promise<{ readFileSync(p: URL, encoding: string): string; readdirSync(p: URL): string[] }>
const folder = new URL('../../../../evals/scenarios/seed/', import.meta.url)

it('evals/scenarios/seed holds 12 seed scenarios, unchanged: node scripts/make_seed_scenarios.mjs', async () => {
  const fs = await loadFs()
  const names = fs.readdirSync(folder).sort()
  expect(names).toEqual(['01', '02', '04', '05', '06', '07', '09', '10', '11', '12', '16', '17'].map((n) => `seed-${n}.json`))
  for (const name of names) {
    const saved: unknown = JSON.parse(fs.readFileSync(new URL(name, folder), 'utf8'))
    expect(saved, name).toStrictEqual(JSON.parse(JSON.stringify(getScenario(name.replace('.json', '')))))
  }
})
