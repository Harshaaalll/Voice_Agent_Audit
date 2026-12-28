// Writes evals/datasets/rule_check_cases.jsonl and rule_check_verdicts.jsonl. Usage, in web/:
//   node scripts/make_rule_check_cases.mjs
// The cases come from src/engine/__tests__/ruleCases.ts. Vite (already a dev dependency) loads the TypeScript.
import { writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const root = fileURLToPath(new URL('..', import.meta.url))
const out = new URL('../../evals/datasets/', import.meta.url)
const server = await createServer({ root, server: { middlewareMode: true, ws: false }, appType: 'custom', logLevel: 'error', optimizeDeps: { noDiscovery: true } })
try {
  const m = await server.ssrLoadModule('/src/engine/__tests__/ruleCases.ts')
  const cases = await m.makeCases()
  const verdicts = m.makeVerdicts(cases)
  const files = { 'rule_check_cases.jsonl': m.render(cases), 'rule_check_verdicts.jsonl': m.render(verdicts) }
  for (const [name, text] of Object.entries(files)) {
    writeFileSync(new URL(name, out), text)
    console.log(`${name}: ${(text.length / 1e6).toFixed(2)} MB`)
  }
  const kinds = (rows) => Object.entries(Object.groupBy(rows, (r) => r.kind)).map(([k, xs]) => `${k} ${xs.length}`).join(', ')
  console.log(`${cases.length} synthetic calls (${kinds(cases)}); ${new Set(cases.map(m.distinctKey)).size} different, ignoring names, months, ids and numbers`)
  console.table(m.countResults(cases))
  console.log(`${verdicts.length} synthetic verdicts (${kinds(verdicts)})`)
} finally {
  await server.close()
}
