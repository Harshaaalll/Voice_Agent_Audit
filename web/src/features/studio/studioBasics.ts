// Small Test Studio helpers the app shell needs on first load. Kept apart from viewModel.ts so the main bundle
// does not carry the whole results view model (it loads with the Studio screen).
import { ALL_FLAWS, type FlawName, type PersonaId, type Verdict, type VerdictColour } from '../../engine'

export const QUICK_DEMO = {
  personas: ['cooperative', 'angry', 'wrong_person', 'hinglish_codeswitch'] as PersonaId[],
  scenarioIds: ['seed-01', 'seed-05', 'seed-06'],
  epochs: 1,
  flaw: 'leakBeforeIdentity' as FlawName,
}

export function flawsOn(flaws: Record<FlawName, boolean>): FlawName[] {
  return ALL_FLAWS.filter((f) => flaws[f])
}

const COLOUR_RANK: Record<VerdictColour, number> = { red: 0, yellow: 1, green: 2 }
/** The colour a verdict shows: the final one, or the provisional one when evidence is short. */
const shownColour = (v: Verdict): VerdictColour => (v.status !== 'insufficient_evidence' ? v.status : v.provisional)

/** True when the shown verdict colour got better (same rule as viewModel.verdictChange().improved). */
export function verdictImproved(before: Verdict, after: Verdict): boolean {
  return COLOUR_RANK[shownColour(after)] > COLOUR_RANK[shownColour(before)]
}
