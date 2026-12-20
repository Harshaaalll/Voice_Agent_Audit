import { buildReport, runAudit } from '../audit'
import { generateSampleCalls } from '../sampleCalls'
import { defaultSetup } from '../select'
import type { AuditReport, AuditSetup, MonitorCall } from '../types'

let cache: Promise<MonitorCall[]> | null = null
/** Sample calls, generated once per test file. */
export function sampleCalls(): Promise<MonitorCall[]> {
  cache ??= generateSampleCalls()
  return cache
}

export const noYield = async () => {}

export async function auditReport(calls: MonitorCall[], setup: AuditSetup = defaultSetup()): Promise<AuditReport> {
  const audits = await runAudit(calls, setup, { yieldFn: noYield })
  return buildReport({ audits, calls, setup, eligibleCalls: calls.length, generatedAt: '2026-12-20T00:00:00.000Z' })
}
