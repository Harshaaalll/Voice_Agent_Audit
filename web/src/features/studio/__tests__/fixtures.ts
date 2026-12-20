import { SEED_SCENARIOS, getPersona, runSuite, type FlawName, type SuiteResult } from '../../../engine'
import { botConfigFor, noFlaws } from '../studioState'
import { QUICK_DEMO } from '../viewModel'
import { DEMO_SEED } from '../runner'

export const quickScenarios = () => SEED_SCENARIOS.filter((s) => QUICK_DEMO.scenarioIds.includes(s.id))

export function flawSet(...on: FlawName[]) {
  const f = noFlaws()
  for (const x of on) f[x] = true
  return f
}

export async function runQuick(flaws = flawSet(QUICK_DEMO.flaw)): Promise<{ result: SuiteResult; config: ReturnType<typeof botConfigFor> }> {
  const config = botConfigFor({ flaws })
  const result = await runSuite({
    scenarios: quickScenarios(),
    personas: QUICK_DEMO.personas.map((p) => getPersona(p)),
    epochs: 1,
    seed: DEMO_SEED,
    botConfig: config,
    expectedCompany: config.companyName,
  })
  return { result, config }
}
