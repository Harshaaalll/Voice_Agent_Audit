// Writes the 12 situations of `vaa test-agent` to evals/scenarios/seed/, one file each. Usage, in web/:
//   node scripts/make_seed_scenarios.mjs
// They are the website's own seed scenarios, unchanged. Vite (already a dev dependency) loads the TypeScript.
import { writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const IDS = ['01', '02', '04', '05', '06', '07', '09', '10', '11', '12', '16', '17'].map((n) => `seed-${n}`)
const root = fileURLToPath(new URL('..', import.meta.url))
const out = new URL('../../evals/scenarios/seed/', import.meta.url)
const server = await createServer({ root, server: { middlewareMode: true, ws: false }, appType: 'custom', logLevel: 'error', optimizeDeps: { noDiscovery: true } })
try {
  const { getScenario } = await server.ssrLoadModule('/src/engine/scenarios.ts')
  for (const id of IDS) writeFileSync(new URL(`${id}.json`, out), JSON.stringify(getScenario(id), null, 2) + '\n')
  console.log(`${IDS.length} scenarios written`)
} finally {
  await server.close()
}
