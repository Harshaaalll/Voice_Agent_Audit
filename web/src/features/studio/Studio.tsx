import { PERSONA_IDS, geminiStopNote, type FlawName } from '../../engine'
import type { StudioController } from './useStudio'
import { Setup } from './Setup'
import { Player } from './Player'
import { CheckList, CompareCard, CoverageGrid, GatePanel, IssuesList, ResultsTable, VerdictCard } from './Results'
import { gateState, verdictView } from './viewModel'
import { botConfigFor } from './studioState'

/**
 * Text for the polite live region. While running it changes only every 10% (so a screen reader hears
 * at most ~11 progress messages per run, not one per call).
 */
export function announcement(ctl: StudioController): string {
  const r = ctl.state.run
  if (r.status === 'running') {
    const step = r.total ? Math.floor((r.done / r.total) * 10) * 10 : 0
    return `Running ${r.total} calls. ${step}% done.`
  }
  if (r.status === 'idle' && ctl.state.notice) return ctl.state.notice
  if (r.status === 'error') return r.error ?? 'Run failed.'
  if (r.status === 'done' && r.result) {
    const v = verdictView(r.result.verdict)
    return `Run finished. Verdict: ${v.title}. ${v.firm ? '' : 'Not enough evidence for a final verdict.'}`
  }
  return ''
}

export function Studio({ ctl }: { ctl: StudioController }) {
  const { state, dispatch } = ctl
  const run = state.run
  const result = run.result
  const convs = run.conversations

  const openId = state.open?.conversationId ?? state.liveId ?? convs[0]?.id ?? null
  const index = Math.max(0, convs.findIndex((c) => c.id === openId))
  const current = convs.find((c) => c.id === openId) ?? null
  const animated = !state.open && current !== null && current.id === state.liveId
  const gate = gateState({ result, running: run.status === 'running', runConfigHash: run.configHash, currentConfigHash: ctl.currentConfigHash })

  const open = (conversationId: string, turn: number | null = null) => dispatch({ type: 'open', conversationId, turn })
  const turnOff = (flaws: FlawName[]) => {
    const next = { ...state.flaws }
    for (const f of flaws) next[f] = false
    ctl.run({ flaws: next })
  }
  const live = announcement(ctl)
  const cfg = botConfigFor(state)

  return (
    <div className="container">
      <div className="sr-only" aria-live="polite">
        {live}
      </div>
      <div style={{ paddingTop: 'var(--sp-6)' }}>
        <div className="eyebrow">Test Studio</div>
        <h1 style={{ fontSize: 'var(--fs-2xl)', marginTop: 6 }}>Run AI callers against {cfg.agentName}, the {cfg.companyName} bot</h1>
        <p className="muted" style={{ marginTop: 6 }}>
          Everything below is simulated in your browser on fictional data. Pick callers and scenarios, switch practice flaws on or off, then
          press Run.
        </p>
      </div>
      {state.notice && run.status !== 'running' && (
        <p className="banner banner-info" style={{ marginTop: 16 }}>
          {state.notice}
        </p>
      )}
      {run.status === 'error' && (
        <p className="banner banner-bad" role="alert" style={{ marginTop: 16 }}>
          {run.error}
        </p>
      )}
      <div className="studio">
        <Setup ctl={ctl} />
        <div className="stack" style={{ minWidth: 0 }}>
          {run.status === 'running' && (
            <div className="progress" role="progressbar" aria-valuemin={0} aria-valuemax={run.total} aria-valuenow={run.done} aria-label="Calls scored">
              <div style={{ width: `${run.total ? (run.done / run.total) * 100 : 0}%` }} />
            </div>
          )}
          {run.geminiStopped && (
            <p className="banner banner-warn" role="status">
              {geminiStopNote(run.geminiStopped)}
            </p>
          )}
          <Player
            conversation={current}
            animated={animated}
            focusTurn={state.open?.turn ?? null}
            focusNonce={state.open?.nonce ?? 0}
            index={index}
            total={run.status === 'running' ? run.total : convs.length}
            scenarios={state.scenarios}
            onPrev={() => convs[index - 1] && open(convs[index - 1]!.id)}
            onNext={() => convs[index + 1] && open(convs[index + 1]!.id)}
            onQuickDemo={() => dispatch({ type: 'quickDemo' })}
          />
        </div>
        <div className="stack" style={{ minWidth: 0 }}>
          <VerdictCard result={result} running={run.status === 'running'} progress={`${run.done} of ${run.total}`} />
          <GatePanel gate={gate} />
          <CheckList result={result} onJump={open} />
        </div>
      </div>
      <div className="studio-below">
        {result && run.config && (
          <IssuesList result={result} config={run.config} scenarios={state.scenarios} onOpen={open} onTurnOff={turnOff} />
        )}
        {result && state.previous && <CompareCard before={state.previous.result} after={result} />}
        <CoverageGrid result={result} personaIds={PERSONA_IDS} scenarios={state.scenarios} onOpen={(id) => open(id)} />
        <ResultsTable result={result} scenarios={state.scenarios} selectedId={current?.id ?? null} onOpen={open} />
      </div>
    </div>
  )
}
