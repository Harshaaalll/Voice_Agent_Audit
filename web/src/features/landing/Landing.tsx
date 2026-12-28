import { useEffect, useRef, useState } from 'react'
import { animate, motion, useInView } from 'motion/react'
import { CHECK_NAMES, PERSONAS, SEED_SCENARIOS } from '../../engine'
import { ease, useReduce } from '../../ui/motion'
import { pathOf } from '../../app/routes'

export const HERO = {
  eyebrow: 'VOICE AI QUALITY · OPEN SOURCE',
  line1: 'Test a voice bot',
  line2: 'before your customers do.',
  sub: 'Fake callers chat with a built-in demo bot, in text. Each broken rule is pinned to the exact turn. You get a Green, Yellow or Red verdict.',
}

export interface TermLine {
  text: string
  tone: 'cmd' | 'ok' | 'bad' | 'muted'
}

/** Mirrors the real quick demo (12 calls, practice flaw "shares the amount before checking who is speaking"). */
export const TERMINAL_LINES: TermLine[] = [
  { text: 'Quick demo: 12 calls, one practice flaw on', tone: 'cmd' },
  { text: '▸ Cooperative × Promise to pay ...... ✗ T1 amount before ID check', tone: 'bad' },
  { text: '▸ Wrong person × Relative asks ...... ✗ T1 amount before ID check', tone: 'bad' },
  { text: 'verdict: RED  (leak: amount told before ID check → automatic Red)', tone: 'bad' },
  { text: 'Run again: same 12 calls, flaw off', tone: 'cmd' },
  { text: `▸ 12 of 12 calls ................... ✓ ${CHECK_NAMES.length}/${CHECK_NAMES.length} rules passed or n/a`, tone: 'ok' },
  { text: 'verdict: PROVISIONAL GREEN  (not enough evidence for a final call)', tone: 'muted' },
]

/** Fact chips are counts of what is in the app, not quality claims. */
export const FACTS = [
  { value: PERSONAS.length, label: 'AI callers' },
  { value: SEED_SCENARIOS.length, label: 'scenarios' },
  { value: CHECK_NAMES.length, label: 'rule checks' },
  { value: 0, label: 'keys needed' },
]

function Words({ text, delay, reduce }: { text: string; delay: number; reduce: boolean }) {
  const words = text.split(' ')
  return (
    <>
      {words.map((w, i) => (
        <motion.span
          key={i}
          className="word"
          initial={reduce ? false : { opacity: 0, y: 24, filter: 'blur(6px)' }}
          animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
          transition={{ duration: 0.6, ease, delay: delay + i * 0.06 }}
        >
          {w + (i < words.length - 1 ? ' ' : '')}
        </motion.span>
      ))}
    </>
  )
}

function TerminalCard() {
  const reduce = useReduce()
  const ref = useRef<HTMLDivElement>(null)
  const inView = useInView(ref, { once: true })
  const full = TERMINAL_LINES.map((l) => l.text.length)
  const total = full.reduce((a, b) => a + b, 0)
  const [chars, setChars] = useState(reduce ? total : 0)
  const [nonce, setNonce] = useState(0)

  useEffect(() => {
    if (reduce) {
      setChars(total)
      return
    }
    if (!inView) return
    setChars(0)
    const id = setInterval(() => {
      setChars((c) => {
        if (c >= total) {
          clearInterval(id)
          return c
        }
        return c + 2
      })
    }, 18)
    return () => clearInterval(id)
  }, [inView, reduce, total, nonce])

  let left = chars
  return (
    <div className="terminal" ref={ref} aria-label="Example result from Test Studio">
      <div className="terminal-bar" aria-hidden="false">
        <i /> <i /> <i />
        <button type="button" onClick={() => setNonce((n) => n + 1)} aria-label="Replay the example">
          ↻
        </button>
      </div>
      <div className="terminal-body">
        <span className="sr-only">{TERMINAL_LINES.map((l) => l.text).join('\n')}</span>
        <span aria-hidden="true">
          {TERMINAL_LINES.map((l, i) => {
            const shown = l.text.slice(0, Math.max(0, left))
            left -= l.text.length
            if (!shown) return null
            return (
              <div key={i} className={`t-${l.tone}`}>
                {shown}
              </div>
            )
          })}
          <span className="cursor" />
        </span>
      </div>
    </div>
  )
}

function FactChip({ value, label }: { value: number; label: string }) {
  const reduce = useReduce()
  const ref = useRef<HTMLDivElement>(null)
  const inView = useInView(ref, { once: true })
  const [n, setN] = useState(reduce ? value : 0)
  useEffect(() => {
    if (reduce) {
      setN(value)
      return
    }
    if (!inView) return
    const c = animate(0, value, { duration: 0.7, ease, onUpdate: (v) => setN(Math.round(v)) })
    return () => c.stop()
  }, [inView, reduce, value])
  return (
    <div className="fact" ref={ref}>
      <b>{n}</b>
      <span>{label}</span>
    </div>
  )
}

/** Three tools: what to use before launch and after launch. */
export const TOOLS = [
  {
    route: 'bot' as const,
    stage: 'Before launch',
    title: 'Bot Studio',
    body: "Change the bot's script, limits and tools in plain forms. Settings come in layers, every change is checked, and you can undo or roll back. Chat with it, then run it in Test Studio.",
    cta: 'Open Bot Studio',
  },
  {
    route: 'studio' as const,
    stage: 'Before launch',
    title: 'Test Studio',
    body: 'Fake callers chat with the demo bot. Every broken rule is pinned to the exact turn, with a Green, Yellow or Red verdict.',
    cta: 'Open Test Studio',
  },
  {
    route: 'monitor' as const,
    stage: 'After launch',
    title: 'Monitor',
    body: 'Paste or upload call transcripts and check them with the same rules. See what fails most, why, and whether it is getting worse.',
    cta: 'Open Monitor',
  },
]

export function Landing(props: { onStartTour: () => void }) {
  const reduce = useReduce()
  const fade = (d: number) =>
    reduce ? {} : { initial: { opacity: 0, y: 12 }, animate: { opacity: 1, y: 0 }, transition: { duration: 0.32, ease, delay: d } }
  return (
    <div className="container">
      <section className="hero" aria-labelledby="hero-title">
        <div>
          <motion.div className="eyebrow" {...fade(0.2)}>
            {HERO.eyebrow}
          </motion.div>
          <h1 id="hero-title">
            <span className="line">
              <Words text={HERO.line1} delay={0} reduce={reduce} />
            </span>
            <span className="line accent">
              <Words text={HERO.line2} delay={0.25} reduce={reduce} />
            </span>
          </h1>
          <motion.p className="hero-sub" {...fade(0.3)}>
            {HERO.sub}
          </motion.p>
          <motion.div className="hero-ctas" {...fade(0.4)}>
            <button type="button" className="pill pill-primary pill-lg" onClick={props.onStartTour}>
              Start guided demo →
            </button>
            <a className="pill pill-lg" href={pathOf('studio')}>
              Open Test Studio
            </a>
            <a className="pill pill-ghost pill-lg" href={pathOf('how')}>
              See how it works
            </a>
          </motion.div>
          <motion.p className="keynote" {...fade(0.45)}>
            No API key needed. Everything runs in your browser. The guided demo takes about a minute.
          </motion.p>
        </div>
        <TerminalCard />
      </section>

      <div className="facts">
        {FACTS.map((f) => (
          <FactChip key={f.label} value={f.value} label={f.label} />
        ))}
      </div>

      <section className="section" aria-labelledby="tools-title">
        <div className="eyebrow">What's inside</div>
        <h2 id="tools-title">Before launch and after</h2>
        <div className="grid-3">
          {TOOLS.map((t) => (
            <motion.div key={t.route} className="card stack" whileHover={reduce ? {} : { y: -4 }}>
              <span className={`badge ${t.stage === 'Before launch' ? 'badge-accent' : 'badge-info'}`} style={{ alignSelf: 'flex-start' }}>
                {t.stage}
              </span>
              <h3 style={{ fontSize: 'var(--fs-xl)' }}>{t.title}</h3>
              <p className="muted">{t.body}</p>
              <a className="pill" href={pathOf(t.route)}>
                {t.cta} →
              </a>
            </motion.div>
          ))}
        </div>
      </section>

      <section className="section" aria-labelledby="limits-title">
        <h2 id="limits-title">Honest limits</h2>
        <ul className="limits guide-limits">
          <li>Text only. No real phone calls, audio or accents.</li>
          <li>It tests a built-in demo bot, not yours.</li>
          <li>Small runs give "not enough evidence". That is on purpose.</li>
          <li>All companies, people and amounts are made up.</li>
        </ul>
        <p className="guide-next">
          <a href={pathOf('how')}>All limits and what the colours mean</a>
        </p>
      </section>
    </div>
  )
}
