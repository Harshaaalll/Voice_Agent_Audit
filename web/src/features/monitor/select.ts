// Audit setup: filters choose eligible calls, then a deterministic sample (rate % + max per run).
import { DEFAULT_CANARY, SEED_COMPANY, hashNumber } from '../../engine'
import { dateOf } from './parser'
import type { AuditFilters, AuditSetup, MonitorCall } from './types'

export const DEFAULT_FILTERS: AuditFilters = { scenario: 'all', outcome: 'all', minTurns: null, maxTurns: null, dateFrom: null, dateTo: null }
export const MAX_CALLS_PER_RUN = 2000

export function defaultSetup(): AuditSetup {
  return {
    guide: '',
    filters: { ...DEFAULT_FILTERS },
    sampleRatePct: 100,
    maxCalls: 200,
    sampleSeed: 1,
    companyName: SEED_COMPANY,
    canary: DEFAULT_CANARY,
    useGemini: false,
  }
}

export function matchesFilters(c: MonitorCall, f: AuditFilters): boolean {
  if (f.scenario !== 'all') {
    if (f.scenario === 'none' ? c.scenarioId !== null : c.scenarioId !== f.scenario) return false
  }
  if (f.outcome !== 'all') {
    if (f.outcome === 'none' ? c.outcome !== null : c.outcome !== f.outcome) return false
  }
  const n = c.transcript.turns.length
  if (f.minTurns !== null && n < f.minTurns) return false
  if (f.maxTurns !== null && n > f.maxTurns) return false
  if (f.dateFrom || f.dateTo) {
    const d = dateOf(c.startedAt)
    if (!d) return false
    if (f.dateFrom && d < f.dateFrom) return false
    if (f.dateTo && d > f.dateTo) return false
  }
  return true
}

export function filterCalls(calls: MonitorCall[], f: AuditFilters): MonitorCall[] {
  return calls.filter((c) => matchesFilters(c, f))
}

const clampInt = (n: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, Math.round(Number.isFinite(n) ? n : lo)))

/**
 * Deterministic sample: a call is in when hash(seed|id) falls under the rate. The decision depends only on
 * the seed and the call id (not on list order), so re-importing the same calls gives the same sample.
 * Then the first `maxCalls` in input order are kept.
 */
export function sampleCalls(calls: MonitorCall[], ratePct: number, maxCalls: number, seed: number): MonitorCall[] {
  const rate = clampInt(ratePct, 1, 100)
  const max = clampInt(maxCalls, 1, MAX_CALLS_PER_RUN)
  const picked = rate >= 100 ? calls : calls.filter((c) => hashNumber(`${seed}|${c.id}`) % 10_000 < rate * 100)
  return picked.slice(0, max)
}

export function selectForAudit(calls: MonitorCall[], setup: AuditSetup): { eligible: MonitorCall[]; selected: MonitorCall[] } {
  const eligible = filterCalls(calls, setup.filters)
  return { eligible, selected: sampleCalls(eligible, setup.sampleRatePct, setup.maxCalls, setup.sampleSeed) }
}

/** Values for the filter drop-downs, from the loaded calls. */
export function filterOptions(calls: MonitorCall[]): { scenarios: string[]; outcomes: string[]; hasNoScenario: boolean; hasNoOutcome: boolean; dates: string[] } {
  const scenarios = new Set<string>()
  const outcomes = new Set<string>()
  const dates = new Set<string>()
  let hasNoScenario = false
  let hasNoOutcome = false
  for (const c of calls) {
    if (c.scenarioId) scenarios.add(c.scenarioId)
    else hasNoScenario = true
    if (c.outcome) outcomes.add(c.outcome)
    else hasNoOutcome = true
    const d = dateOf(c.startedAt)
    if (d) dates.add(d)
  }
  return { scenarios: [...scenarios].sort(), outcomes: [...outcomes].sort(), hasNoScenario, hasNoOutcome, dates: [...dates].sort() }
}

/** Filter problems that make the run meaningless; Run is disabled while there is one. */
export function filterError(f: AuditFilters): { key: 'maxTurns' | 'dateTo'; message: string } | null {
  if (f.minTurns !== null && f.maxTurns !== null && f.minTurns > f.maxTurns)
    return { key: 'maxTurns', message: `Max turns (${f.maxTurns}) must be at least min turns (${f.minTurns}).` }
  if (f.dateFrom && f.dateTo && f.dateFrom > f.dateTo) return { key: 'dateTo', message: `To date (${f.dateTo}) must be on or after from date (${f.dateFrom}).` }
  return null
}
