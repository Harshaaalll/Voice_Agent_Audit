// W5 Monitor: after-launch analysis of call transcripts with the same rule checks as the Test Studio.
import { useMemo, useRef, useState } from 'react'
import { motion } from 'motion/react'
import type { GeminiStop } from '../../engine'
import { getKey, useHasKey } from '../../app/keyStore'
import { fadeUp, useReduce } from '../../ui/motion'
import { PARTIAL_LABEL, buildReport, runAudit } from './audit'
import { CallDetail } from './CallDetail'
import { ImportPanel } from './ImportPanel'
import { parseTranscripts } from './parser'
import { reportFileName, reportToJson, reportToMarkdown, downloadText } from './report'
import { CallsTable, IssuesCard, TopChecksCard, TrendCard, VerdictCard, WhyCard } from './Results'
import { generateSampleCalls } from './sampleCalls'
import { defaultSetup, filterError, filterOptions, selectForAudit } from './select'
import { SetupPanel } from './SetupPanel'
import type { AuditReport, AuditSetup, MonitorCall, ParseResult } from './types'
import './monitor.css'

export interface MonitorProps {
  /** For tests / deep links: start with these calls loaded. */
  initialCalls?: MonitorCall[]
  /** For tests: start with a finished report. */
  initialReport?: AuditReport
}

export function Monitor({ initialCalls = [], initialReport }: MonitorProps) {
  const reduce = useReduce()
  const hasKey = useHasKey()
  const [calls, setCalls] = useState<MonitorCall[]>(initialCalls)
  const [parse, setParse] = useState<ParseResult | null>(null)
  const [origin, setOrigin] = useState<string | null>(null)
  const [setup, setSetup] = useState<AuditSetup>(defaultSetup)
  const [loading, setLoading] = useState(false)
  const [running, setRunning] = useState(false)
  const [progress, setProgress] = useState<{ done: number; total: number } | null>(null)
  const [geminiStopped, setGeminiStopped] = useState<GeminiStop | null>(null)
  const [report, setReport] = useState<AuditReport | null>(initialReport ?? null)
  const [reportCalls, setReportCalls] = useState<MonitorCall[]>(initialCalls)
  const [openId, setOpenId] = useState<string | null>(null)
  const stopRef = useRef(false)
  /** The button that opened the drill-down, so focus can go back to it on close. */
  const openerRef = useRef<HTMLElement | null>(null)
  const openCallId = (id: string) => {
    const el = document.activeElement
    openerRef.current = el instanceof HTMLElement && el !== document.body ? el : null
    setOpenId(id)
  }
  const closeCall = () => {
    setOpenId(null)
    const el = openerRef.current
    openerRef.current = null
    if (el) requestAnimationFrame(() => (el.isConnected ? el.focus() : undefined))
  }

  const options = useMemo(() => filterOptions(calls), [calls])
  const { eligible, selected } = useMemo(() => selectForAudit(calls, setup), [calls, setup])

  const loadCalls = (next: MonitorCall[], p: ParseResult, from: string) => {
    setParse(p)
    setOrigin(from)
    setCalls(next)
    setSetup((s) => ({ ...s, filters: defaultSetup().filters }))
  }

  const onText = (text: string, from: string) => {
    const p = parseTranscripts(text)
    if (p.calls.length > 0) loadCalls(p.calls, p, from)
    else {
      setParse(p)
      setOrigin(from)
    }
  }

  const onSample = async () => {
    setLoading(true)
    try {
      const sample = await generateSampleCalls()
      loadCalls(sample, { calls: sample, errors: [], format: 'json', truncated: false }, 'sample calls')
    } finally {
      setLoading(false)
    }
  }

  const onFileError = (message: string) => {
    setParse({ calls: [], errors: [{ message }], format: 'empty', truncated: true })
    setOrigin('file')
  }

  const onRun = async () => {
    if (running || selected.length === 0 || filterError(setup.filters)) return
    stopRef.current = false
    setRunning(true)
    setGeminiStopped(null)
    setOpenId(null)
    setProgress({ done: 0, total: selected.length })
    const runSetup = { ...setup, filters: { ...setup.filters } }
    const runCalls = selected
    try {
      const audits = await runAudit(runCalls, runSetup, {
        geminiKey: runSetup.useGemini ? getKey() : null,
        shouldStop: () => stopRef.current,
        onProgress: (done, total) => setProgress({ done, total }),
        onGeminiStopped: setGeminiStopped,
      })
      if (audits.length > 0) {
        setReport(
          buildReport({
            audits,
            calls: runCalls,
            setup: runSetup,
            eligibleCalls: eligible.length,
            generatedAt: new Date().toISOString(),
            plannedCalls: runCalls.length,
            stopped: stopRef.current,
          }),
        )
        setReportCalls(runCalls)
      }
    } finally {
      setRunning(false)
    }
  }

  const open = report && openId ? report.calls.find((a) => a.callId === openId) : undefined
  const openCall = openId ? reportCalls.find((c) => c.id === openId) : undefined
  const anim = reduce ? {} : fadeUp

  return (
    <div className="container mon">
      <header className="mon-head">
        <p className="eyebrow">Monitor</p>
        <h1>Audit real call transcripts with the same rules</h1>
        <p className="muted">Import calls from a running bot, choose which to audit, and get a verdict, trends and the reasons calls fail.</p>
      </header>

      <ImportPanel onText={onText} onSample={onSample} onFileError={onFileError} busy={loading || running} lastParse={parse} lastOrigin={origin} loadedCount={calls.length} />

      <SetupPanel
        setup={setup}
        onChange={setSetup}
        options={options}
        eligible={eligible.length}
        selected={selected.length}
        hasKey={hasKey}
        running={running}
        progress={progress}
        geminiStopped={geminiStopped}
        onRun={onRun}
        onStop={() => {
          stopRef.current = true
        }}
        disabled={loading || calls.length === 0}
      />

      {report ? (
        <motion.div className="mon-results" key={report.generatedAt} {...anim} aria-labelledby="mon-results-h">
          <div className="mon-results-head">
            <h2 id="mon-results-h">3 · Results</h2>
            <div className="row">
              <button type="button" className="pill pill-sm" onClick={() => downloadText(reportToJson(report), reportFileName(report, 'json'), 'application/json')}>
                Download JSON
              </button>
              <button type="button" className="pill pill-sm" onClick={() => downloadText(reportToMarkdown(report), reportFileName(report, 'md'), 'text/markdown')}>
                Download Markdown
              </button>
            </div>
          </div>
          {report.partial && (
            <div className="banner banner-warn mon-partial" role="status">
              <strong>{PARTIAL_LABEL}.</strong> Audited {report.partial.audited} of {report.partial.planned} selected calls ({report.partial.reason}). The verdict, trends and
              exports cover only these calls. Run again to audit all of them.
            </div>
          )}
          {report.guide.trim() && (
            <section className="card mon-guide" aria-label="Audit guide used for this run">
              <h3 className="card-title">Audit guide</h3>
              <p className="mon-pre">{report.guide}</p>
            </section>
          )}
          <div className="mon-grid">
            <VerdictCard report={report} />
            <TrendCard report={report} />
            <TopChecksCard report={report} />
            <WhyCard report={report} />
            <div className="mon-wide">
              <IssuesCard report={report} onOpen={openCallId} />
            </div>
            <div className="mon-wide">
              <CallsTable report={report} selected={openId} onOpen={openCallId} />
            </div>
            {open && openCall && (
              <div className="mon-wide">
                <CallDetail call={openCall} audit={open} onClose={closeCall} />
              </div>
            )}
          </div>
        </motion.div>
      ) : (
        <section className="card empty" aria-live="polite">
          <h3>No audit yet</h3>
          <p>{calls.length === 0 ? 'Import transcripts or load the sample calls to start.' : 'Pick your filters and press Run audit.'}</p>
        </section>
      )}
    </div>
  )
}
