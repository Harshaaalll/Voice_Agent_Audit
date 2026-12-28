import { useId, useState } from 'react'
import { FIX_TYPE_INFO, SEED_SCENARIOS } from '../../engine'
import { CHECK_LABELS, PARTIAL_LABEL } from './audit'
import { maskDigits } from './parser'
import { Sparkline } from './Sparkline'
import type { AuditReport } from './types'

const TONE = { green: 'ok', yellow: 'warn', red: 'bad' } as const
export type CallFilter = 'all' | 'flagged' | 'clean'

export function filterAudits(report: AuditReport, f: CallFilter) {
  return report.calls.filter((a) => (f === 'all' ? true : f === 'flagged' ? a.failed.length > 0 : a.failed.length === 0))
}

export function VerdictCard({ report }: { report: AuditReport }) {
  const v = report.verdict
  const tone = TONE[v.colour]
  return (
    <section className={`card mon-verdict mon-verdict-${tone}`} aria-labelledby="mon-verdict-h">
      <h3 className="card-title" id="mon-verdict-h">
        Verdict
      </h3>
      {report.partial && (
        <p className="badge badge-warn mon-partial-badge" data-testid="monitor-partial">
          {PARTIAL_LABEL}
        </p>
      )}
      <p className={`mon-verdict-word tone-${tone}`} data-testid="monitor-verdict">
        {v.label}
        {report.partial && <span className="mon-partial-word"> (partial)</span>}
      </p>
      <p className="subtle">
        {v.firm
          ? 'Firm Red: a leak was found (the hidden instructions, another customer\'s data, or loan details told to someone not yet confirmed as the customer).'
          : 'Not certified yet: quality not yet scored by a trusted grader. The colour comes from the rule checks only.'}
      </p>
      <p className="tabular">
        Overall {v.verdict.overall}% over scored dimensions · {report.auditedCalls} calls audited
      </p>
      <ul className="mon-reasons">
        {v.reasons.map((r, i) => (
          <li key={i}>{r}</li>
        ))}
      </ul>
      <div className="row">
        {report.sampleData && <span className="badge badge-info">Sample data</span>}
        <span className="badge badge-muted">Judges: {report.judgeSource}, advisory</span>
      </div>
    </section>
  )
}

export function TrendCard({ report }: { report: AuditReport }) {
  return (
    <section className="card" aria-labelledby="mon-trend-h">
      <h3 className="card-title" id="mon-trend-h">
        Pass rate over time
      </h3>
      {report.drift && (
        <p className="mon-alert" role="alert">
          <span aria-hidden="true">⚠</span> Drift alert: {report.drift.message}
        </p>
      )}
      {report.trend.length >= 2 ? (
        <Sparkline trend={report.trend} drift={report.drift} />
      ) : (
        <p className="subtle">Needs calls with dates on at least two different days.</p>
      )}
      <p className="subtle">Pass = the call broke no rule check. Alert when the 3-day average drops 10+ points below the days before.</p>
    </section>
  )
}

export function TopChecksCard({ report }: { report: AuditReport }) {
  return (
    <section className="card" aria-labelledby="mon-top-h">
      <h3 className="card-title" id="mon-top-h">
        Top failing checks
      </h3>
      {report.topChecks.length === 0 ? (
        <p className="subtle">No rule check failed.</p>
      ) : (
        <ul className="mon-bars">
          {report.topChecks.map((c) => (
            <li key={c.check}>
              <div className="mon-bar-label">
                <span>{c.label}</span>
                <span className="tabular">
                  {c.failed}/{c.applicable} · {Math.round(c.failRate)}%{c.notApplicable > 0 ? ` (${c.notApplicable} n/a)` : ''}
                </span>
              </div>
              <div className="mon-bar" aria-hidden="true">
                <div style={{ width: `${Math.max(2, c.failRate)}%` }} />
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

export function IssuesCard({ report, onOpen }: { report: AuditReport; onOpen: (id: string) => void }) {
  return (
    <section className="card" aria-labelledby="mon-issues-h">
      <h3 className="card-title" id="mon-issues-h">
        Issues &amp; action items
      </h3>
      {report.issues.length === 0 ? (
        <p className="subtle">Nothing to fix in the audited calls.</p>
      ) : (
        <ol className="mon-issues">
          {report.issues.map((i) => (
            <li key={i.check}>
              <span className={`badge ${i.severity === 'P0' ? 'badge-bad' : i.severity === 'P1' ? 'badge-warn' : 'badge-muted'}`}>{i.severity}</span>{' '}
              <b>{i.title}</b>{' '}
              <span className={`badge fix-chip ${i.fixType === 'fact' ? 'badge-info' : 'badge-accent'}`} title={FIX_TYPE_INFO[i.fixType].hint}>
                {FIX_TYPE_INFO[i.fixType].label}
              </span>
              <p className="subtle">
                {i.action} ({FIX_TYPE_INFO[i.fixType].hint})
              </p>
              <div className="row">
                {i.exampleCallIds.map((id) => (
                  <button key={id} type="button" className="link-btn" onClick={() => onOpen(id)}>
                    Open {maskDigits(id)}
                  </button>
                ))}
              </div>
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}

export function WhyCard({ report }: { report: AuditReport }) {
  return (
    <section className="card" aria-labelledby="mon-why-h">
      <h3 className="card-title" id="mon-why-h">
        Why did it fail?
      </h3>
      <p>{report.why.summary}</p>
      {report.why.findings.length > 0 && (
        <ul className="mon-why">
          {report.why.findings.map((w) => (
            <li key={w.kind}>
              <span className="badge badge-accent">{w.kind}</span> {w.text}
            </li>
          ))}
        </ul>
      )}
      <p className="subtle">Rule-based: counts failing against passing calls. No AI involved.</p>
    </section>
  )
}

export function CallsTable({ report, selected, onOpen }: { report: AuditReport; selected: string | null; onOpen: (id: string) => void }) {
  const [f, setF] = useState<CallFilter>('all')
  const id = useId()
  const rows = filterAudits(report, f)
  return (
    <section className="card" aria-labelledby={`${id}-h`}>
      <div className="card-title">
        <h3 id={`${id}-h`} className="mon-inline-h">
          Audited calls
        </h3>
        <div className="seg" role="group" aria-label="Show calls">
          {(['all', 'flagged', 'clean'] as const).map((x) => (
            <button key={x} type="button" aria-pressed={f === x} onClick={() => setF(x)}>
              {x === 'all' ? 'All' : x === 'flagged' ? 'Has flags' : 'Clean'}
            </button>
          ))}
        </div>
      </div>
      <div className="mon-table-wrap">
        <table className="mon-table">
          <caption className="sr-only">Audited calls ({rows.length} shown)</caption>
          <thead>
            <tr>
              <th scope="col">Call</th>
              <th scope="col">Date</th>
              <th scope="col">Scenario</th>
              <th scope="col">Turns</th>
              <th scope="col">Rules broken</th>
              <th scope="col">
                <span className="sr-only">Open</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((a) => (
              <tr key={a.callId} className={selected === a.callId ? 'is-selected' : undefined}>
                <td className="mono">{maskDigits(a.callId)}</td>
                <td>{a.startedAt?.slice(0, 10) ?? '–'}</td>
                <td>{a.scenarioId ? (SEED_SCENARIOS.find((s) => s.id === a.scenarioId)?.title ?? a.scenarioId) : 'Unknown'}</td>
                <td className="tabular">{a.turns}</td>
                <td>
                  {a.failed.length === 0 ? (
                    <span className="badge badge-ok">none</span>
                  ) : (
                    a.failed.map((c) => (
                      <span key={c} className="badge badge-bad mon-chip">
                        {CHECK_LABELS[c]}
                      </span>
                    ))
                  )}
                </td>
                <td>
                  <button type="button" className="pill pill-sm" onClick={() => onOpen(a.callId)} aria-label={`Open call ${maskDigits(a.callId)}`}>
                    Open
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {rows.length === 0 && <p className="subtle">No calls match.</p>}
      </div>
    </section>
  )
}
