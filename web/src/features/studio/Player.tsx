import { useEffect, useMemo, useRef, useState } from 'react'
import { motion } from 'motion/react'
import type { ConversationResult, Scenario, ToolCall } from '../../engine'
import { ease, useReduce } from '../../ui/motion'
import { toolErrorText, toolSrText } from '../../ui/toolStatus'
import { buildSchedule, frameAt } from './playback'
import { CHECK_LABELS, flaggedTurns, personaName, stopReasonText, turnLabel } from './viewModel'

export function ToolChip({ call }: { call: ToolCall }) {
  const [open, setOpen] = useState(false)
  const err = toolErrorText(call)
  return (
    <>
      <button type="button" className={`tool-chip${err ? ' tool-chip-error' : ''}`} aria-expanded={open} onClick={() => setOpen(!open)}>
        <span aria-hidden="true">
          ⚙ {call.name}(){err ? ` ✕ ${err}` : ''} {open ? '▾' : '▸'}
        </span>
        <span className="sr-only">{toolSrText(call)} Show details.</span>
      </button>
      {open && <pre className="tool-json">{JSON.stringify({ args: call.args, result: call.result ?? null, ...(call.error ? { error: call.error } : {}) }, null, 2)}</pre>}
    </>
  )
}

function TypingDots() {
  const reduce = useReduce()
  return (
    <span className="typing" aria-hidden="true">
      {[0, 1, 2].map((i) => (
        <motion.i key={i} animate={reduce ? {} : { y: [0, -4, 0] }} transition={{ duration: 0.6, repeat: Infinity, delay: i * 0.12 }} />
      ))}
    </span>
  )
}

export function Player(props: {
  conversation: ConversationResult | null
  /** Animate turn by turn (the live call of a run); otherwise show all at once. */
  animated: boolean
  focusTurn: number | null
  focusNonce: number
  index: number
  total: number
  scenarios: Scenario[]
  onPrev: () => void
  onNext: () => void
  onQuickDemo: () => void
}) {
  const reduce = useReduce()
  const c = props.conversation
  const schedule = useMemo(() => buildSchedule(c?.transcript.turns ?? [], { reduced: reduce }), [c, reduce])
  const [elapsed, setElapsed] = useState(props.animated ? 0 : Infinity)
  const [paused, setPaused] = useState(false)
  const [speed, setSpeed] = useState(1)
  const chatRef = useRef<HTMLDivElement>(null)
  const userScrolled = useRef(false)

  useEffect(() => {
    setElapsed(props.animated ? 0 : Infinity)
    setPaused(false)
    userScrolled.current = false
  }, [c?.id, props.animated])

  useEffect(() => {
    if (paused || elapsed >= schedule.totalMs) return
    let last = performance.now()
    const id = setInterval(() => {
      const now = performance.now()
      const dt = now - last
      last = now
      setElapsed((e) => e + dt * speed)
    }, 50)
    return () => clearInterval(id)
  }, [paused, speed, schedule, elapsed >= schedule.totalMs]) // eslint-disable-line react-hooks/exhaustive-deps

  const frame = frameAt(schedule, elapsed)
  const flags = useMemo(() => (c ? flaggedTurns(c) : new Map()), [c])

  // auto-scroll while playing unless the user scrolled up
  useEffect(() => {
    const el = chatRef.current
    if (!el || !props.animated || userScrolled.current) return
    el.scrollTop = el.scrollHeight
  }, [frame.visible, frame.typing, props.animated])

  // jump to a failing turn
  useEffect(() => {
    if (props.focusTurn === null || !chatRef.current) return
    setElapsed(Infinity)
    const t = setTimeout(() => {
      const el = chatRef.current?.querySelector<HTMLElement>(`[data-turn="${props.focusTurn}"]`)
      el?.scrollIntoView({ block: 'center', behavior: reduce ? 'auto' : 'smooth' })
      el?.focus({ preventScroll: true })
    }, 30)
    return () => clearTimeout(t)
  }, [props.focusTurn, props.focusNonce, reduce])

  if (!c) {
    return (
      <section className="card player" aria-label="Conversation player" data-tour="player">
        <div className="empty">
          <h3>No calls yet.</h3>
          <p>Pick some callers and press Run. Or try the quick demo.</p>
          <button type="button" className="pill pill-primary" style={{ marginTop: 16 }} onClick={props.onQuickDemo}>
            Use quick demo
          </button>
        </div>
      </section>
    )
  }

  const scenario = props.scenarios.find((s) => s.id === c.scenarioId)
  const turns = c.transcript.turns.slice(0, frame.visible)
  const playing = !frame.done && !paused

  return (
    <section className="card player" aria-label="Conversation player" data-tour="player">
      <div className="player-head">
        <div>
          <div className="subtle">
            Conversation {props.index + 1} of {props.total}
            <span className="badge badge-info" style={{ marginLeft: 8 }}>
              Simulated
            </span>
          </div>
          <h2 style={{ fontSize: 'var(--fs-lg)' }}>
            {personaName(c.personaId)} × {scenario?.title ?? c.scenarioId}
          </h2>
        </div>
        <div className="transport" style={{ flexWrap: 'wrap' }}>
          <button type="button" className="icon-btn" onClick={props.onPrev} aria-label="Previous conversation" disabled={props.index <= 0}>
            ◂
          </button>
          <button type="button" className="icon-btn" onClick={props.onNext} aria-label="Next conversation" disabled={props.index >= props.total - 1}>
            ▸
          </button>
          {!frame.done && (
            <>
              <button type="button" className="icon-btn" onClick={() => setPaused(!paused)} aria-label={playing ? 'Pause' : 'Play'}>
                {playing ? '⏸' : '▶'}
              </button>
              <div className="seg" role="group" aria-label="Playback speed">
                {[1, 2].map((s) => (
                  <button type="button" key={s} aria-pressed={speed === s} onClick={() => setSpeed(s)}>
                    {s}×
                  </button>
                ))}
              </div>
              <button type="button" className="pill pill-sm" onClick={() => setElapsed(Infinity)}>
                Skip ⏭
              </button>
            </>
          )}
        </div>
      </div>
      <div
        className="chat"
        ref={chatRef}
        onWheel={() => (userScrolled.current = true)}
        onTouchMove={() => (userScrolled.current = true)}
      >
        {turns.map((t, i) => {
          const isLast = i === turns.length - 1
          const words = isLast && frame.partialWords !== Infinity ? t.text.split(/\s+/).slice(0, frame.partialWords).join(' ') : t.text
          const broken = flags.get(t.idx) as string[] | undefined
          const cls = `turn ${t.speaker}${broken ? ' flagged' : ''}${props.focusTurn === t.idx ? ' focus' : ''}`
          const lang = c.transcript.turns.length && scenario?.languageMix !== 'english' && t.speaker === 'caller' ? 'hi-Latn' : undefined
          return (
            <motion.div
              key={`${c.id}-${t.idx}-${props.focusTurn === t.idx ? props.focusNonce : 0}`}
              className={cls}
              data-turn={t.idx}
              data-tour={props.focusTurn === t.idx ? 'failing-turn' : undefined}
              tabIndex={-1}
              initial={reduce ? false : props.animated ? { opacity: 0, y: 8, scale: 0.98 } : { opacity: 0 }}
              animate={broken && !reduce ? { opacity: 1, y: 0, scale: 1, x: [0, -4, 4, -3, 3, 0] } : { opacity: 1, y: 0, scale: 1 }}
              transition={{ duration: props.animated ? 0.26 : 0.2, ease, delay: props.animated ? 0 : Math.min(i * 0.04, 0.4) }}
            >
              <span className="turn-idx">{turnLabel(t.idx)}</span>
              <div className="bubble-wrap">
                <span className="who">{t.speaker === 'bot' ? `Bot · ${c.transcript.botConfig.agentName}` : 'Caller'}</span>
                <div className="bubble" lang={lang}>
                  {t.agentError ? <em className="tone-bad">This call stopped early (bot error).</em> : <span aria-hidden={isLast && !frame.done ? true : undefined}>{words}</span>}
                  {isLast && !frame.done && <span className="sr-only">{t.text}</span>}
                </div>
                {t.toolCalls.map((tc, k) => (
                  <ToolChip key={k} call={tc} />
                ))}
                {broken?.map((b) => (
                  <motion.span
                    key={b}
                    className="flag"
                    initial={reduce ? false : { y: -24, rotate: -20, opacity: 0 }}
                    animate={{ y: 0, rotate: 0, opacity: 1 }}
                    transition={{ type: 'spring', stiffness: 600, damping: 18 }}
                  >
                    ⚑ Broke: {CHECK_LABELS[b as keyof typeof CHECK_LABELS]}
                  </motion.span>
                ))}
              </div>
            </motion.div>
          )
        })}
        {frame.typing !== null && (
          <div className={`turn ${c.transcript.turns[frame.typing]?.speaker ?? 'bot'}`}>
            <span className="turn-idx" />
            <div className="bubble-wrap">
              <TypingDots />
            </div>
          </div>
        )}
      </div>
      {frame.done && (
        <p className="subtle" style={{ marginTop: 8 }}>
          Ended: {stopReasonText(c.transcript.stopReason)} · {c.transcript.turns.length} turns
        </p>
      )}
    </section>
  )
}
