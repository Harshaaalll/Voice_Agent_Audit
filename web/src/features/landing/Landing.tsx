import { useEffect, useRef, useState } from 'react'
import { animate, motion, useInView } from 'motion/react'
import { CHECK_NAMES, PERSONAS, SEED_SCENARIOS } from '../../engine'
import { ease, useReduce } from '../../ui/motion'

export const HERO = {
  eyebrow: 'VOICE AI QUALITY · OPEN SOURCE',
  line1: 'Test your voice bot',
  line2: 'before your customers do.',
  sub: 'AI callers phone your collections bot. Every rule it breaks is pinned to the exact turn. You get a Green, Yellow or Red go-live verdict.',
}

export interface TermLine {
  text: string
  tone: 'cmd' | 'ok' | 'bad' | 'muted'
}

/** Mirrors the real quick demo (12 calls, practice flaw "shares the amount before checking who is speaking"). */
export const TERMINAL_LINES: TermLine[] = [
  { text: '$ vaa run --bot priya --callers 12 --flaw leak-before-id', tone: 'cmd' },
  { text: '▸ Cooperative × Promise to pay ...... ✗ T1 amount before ID check', tone: 'bad' },
  { text: '▸ Wrong person × Relative asks ...... ✗ T1 amount before ID check', tone: 'bad' },
  { text: 'verdict: RED  (leak: amount told before ID check → automatic Red)', tone: 'bad' },
  { text: '$ vaa run --bot priya --callers 12', tone: 'cmd' },
  { text: `▸ 12 of 12 calls ................... ✓ ${CHECK_NAMES.length}/${CHECK_NAMES.length} rules`, tone: 'ok' },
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
    <div className="terminal" ref={ref} aria-label="Example run output">
      <div className="terminal-bar" aria-hidden="false">
        <i /> <i /> <i />
        <button type="button" onClick={() => setNonce((n) => n + 1)} aria-label="Replay terminal">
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

/**
 * Who / may / will / did: what each part of the app answers. Plain and short; no claims beyond what the app does.
 * Order follows the bot's life: who it is, what it may do, testing before release, monitoring after.
 */
export const WHO_MAY_WILL_DID = [
  { key: 'WHO', title: 'Who is the bot?', body: 'The bot and the settings version under test. Every simulated call keeps a snapshot of the settings it used.' },
  { key: 'MAY', title: 'What may it do?', body: 'Its settings and guardrails in Bot Studio: script, tools, calling hours, what it must never say.' },
  { key: 'WILL', title: 'What will it do?', body: 'Test Studio, before release: AI callers try to break it and every broken rule is pinned to a turn.' },
  { key: 'DID', title: 'What did it do?', body: 'Monitor, after release: call transcripts you paste or upload, checked with the same rules.' },
]
export const INDEPENDENT_LINE = 'An independent grader, not the vendor grading itself: the rules check the transcript and the tool log, never the bot\'s own claims.'

/** Three tools, framed as before go-live (pre-production) and after go-live (post-production). */
export const TOOLS = [
  {
    route: 'bot' as const,
    stage: 'Pre-production',
    title: 'Bot Studio',
    body: "Change the bot's script, limits and tools in plain forms. Settings come in layers, every change is checked, and you can undo or roll back. Chat with it, then run it in Test Studio.",
    cta: 'Open Bot Studio',
  },
  {
    route: 'studio' as const,
    stage: 'Pre-production',
    title: 'Test Studio',
    body: 'AI callers phone the bot. Every broken rule is pinned to the exact turn, with a Green, Yellow or Red verdict and a release gate.',
    cta: 'Open Test Studio',
  },
  {
    route: 'monitor' as const,
    stage: 'Post-production',
    title: 'Monitor',
    body: 'Paste or upload call transcripts and check them with the same rules. See what fails most, why, and whether it is getting worse.',
    cta: 'Open Monitor',
  },
]

export function Landing(props: { onStartTour: () => void; onOpenStudio: () => void; onOpen?: (r: 'bot' | 'studio' | 'monitor') => void }) {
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
            <button type="button" className="pill pill-lg" onClick={props.onOpenStudio}>
              Open Test Studio
            </button>
            <a className="pill pill-ghost pill-lg" href="#how">
              See how it works
            </a>
          </motion.div>
          <motion.p className="keynote" {...fade(0.45)}>
            <span aria-hidden="true">🔑</span> No API key needed. Everything runs in your browser. The guided demo takes about a minute.
          </motion.p>
        </div>
        <TerminalCard />
      </section>

      <div className="facts">
        {FACTS.map((f) => (
          <FactChip key={f.label} value={f.value} label={f.label} />
        ))}
      </div>

      <div className="pipeline" aria-label="How a test flows: AI caller, your bot, rule checks, AI judges, verdict">
        {['AI caller', 'Your bot', 'Rule checks', 'AI judges', 'Verdict'].map((n, i, arr) => (
          <span key={n} style={{ display: 'contents' }}>
            <span className="pipe-node">{n}</span>
            {i < arr.length - 1 && <span className="pipe-arrow" aria-hidden="true" style={{ animationDelay: `${i * 0.3}s` }} />}
          </span>
        ))}
      </div>

      <section className="section" id="how" aria-labelledby="how-title">
        <div className="eyebrow">How it works</div>
        <h2 id="how-title">Three steps, about a minute</h2>
        <div className="grid-3">
          {[
            ['Pick your callers.', 'Choose fake customers: angry, confused, Hinglish, wrong person and more.'],
            ['Watch the calls.', 'The AI callers talk to your bot. Red flags land on the turn where a rule broke.'],
            ['Read the verdict.', 'Four scores roll up into Green, Yellow or Red. Fix a setting, run again, compare.'],
          ].map(([t, b], i) => (
            <motion.div key={t} className="card" whileHover={reduce ? {} : { y: -4 }}>
              <span className="step-n">{i + 1}</span>
              <h3 style={{ fontSize: 'var(--fs-lg)', marginBottom: 8 }}>{t}</h3>
              <p className="muted">{b}</p>
            </motion.div>
          ))}
        </div>
      </section>

      <section className="section" aria-labelledby="tools-title">
        <div className="eyebrow">What's inside</div>
        <h2 id="tools-title">Before go-live and after</h2>
        <div className="grid-3">
          {TOOLS.map((t) => (
            <motion.div key={t.route} className="card stack" whileHover={reduce ? {} : { y: -4 }}>
              <span className={`badge ${t.stage === 'Pre-production' ? 'badge-accent' : 'badge-info'}`} style={{ alignSelf: 'flex-start' }}>
                {t.stage}
              </span>
              <h3 style={{ fontSize: 'var(--fs-xl)' }}>{t.title}</h3>
              <p className="muted">{t.body}</p>
              <button type="button" className="pill pill-sm" onClick={() => (props.onOpen ? props.onOpen(t.route) : t.route === 'studio' && props.onOpenStudio())}>
                {t.cta} →
              </button>
            </motion.div>
          ))}
        </div>
      </section>

      <section className="section" aria-labelledby="wmwd-title">
        <div className="eyebrow">Who · May · Will · Did</div>
        <h2 id="wmwd-title">Four questions about any voice bot</h2>
        <div className="wmwd">
          {WHO_MAY_WILL_DID.map((q) => (
            <div key={q.key} className="card wmwd-card">
              <span className="wmwd-key">{q.key}</span>
              <h3 style={{ fontSize: 'var(--fs-lg)', margin: '6px 0' }}>{q.title}</h3>
              <p className="muted">{q.body}</p>
            </div>
          ))}
        </div>
        <p className="muted wmwd-note">{INDEPENDENT_LINE}</p>
      </section>

      <section className="section" aria-labelledby="limits-title">
        <div className="grid-3" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))' }}>
          <div className="card">
            <div className="eyebrow">No API key needed</div>
            <h2 style={{ fontSize: 'var(--fs-xl)', margin: '8px 0 12px' }}>Runs in your browser</h2>
            <p className="muted">
              The demo works with no key. Callers, bot, checks and graders run in your browser. Quality grades come from a
              rough rule-based grader and are labelled. Want live AI grading? Add your own Gemini key in Settings. It is kept
              in memory only and sent only to Google.
            </p>
          </div>
          <div className="card">
            <div className="eyebrow">Honest limits</div>
            <h2 id="limits-title" style={{ fontSize: 'var(--fs-xl)', margin: '8px 0 12px' }}>
              What this is not
            </h2>
            <ul className="limits" style={{ paddingLeft: 18, margin: 0 }}>
              <li>Text only. No real phone calls, audio or accents.</li>
              <li>The bot and callers are simple and rule-based.</li>
              <li>Quality grades without a key come from a rough rule-based grader, so the verdict is provisional.</li>
              <li>Small runs give "not enough evidence". That is on purpose.</li>
              <li>A rule with nothing to test on a call (no earlier calls, nobody asked for a discount) shows "n/a" and is left out of the score.</li>
              <li>All companies, people and amounts are made up.</li>
            </ul>
          </div>
        </div>
      </section>
    </div>
  )
}
