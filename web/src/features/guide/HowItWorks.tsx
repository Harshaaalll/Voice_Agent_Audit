import { VERDICT_THRESHOLDS, QUALITY_JUDGES } from '../../engine'
import { pathOf } from '../../app/routes'
import './guide.css'

const STEPS = [
  ['Pick the callers', 'Choose fake customers: angry, confused, Hinglish, wrong person and more. Choose what each call is about.'],
  ['Watch the calls', 'The callers chat with a built-in demo bot, in text. A red flag lands on the turn where a rule broke.'],
  ['Read the verdict', 'The results roll up into Green, Yellow or Red. Change a setting, run again and compare.'],
]

const PIPELINE = ['AI caller', 'Demo bot', 'Rule checks', 'Quality graders', 'Verdict']

const { green, red, minConversations } = VERDICT_THRESHOLDS

const RESULTS = [
  { word: 'Green', tone: 'ok', body: `Every scored part is at ${green}% or more, and nothing private got out.` },
  { word: 'Yellow', tone: 'warn', body: `Nothing private got out, but a scored part is under ${green}%. Fix the flagged rules first.` },
  { word: 'Red', tone: 'bad', body: `Something private got out, even once, or a scored part is under ${red}%.` },
  {
    word: 'Not enough evidence',
    tone: 'info',
    body: `Fewer than ${minConversations} calls, or a part with no grader we can trust yet. The colour is then marked "provisional": a hint, not an answer.`,
  },
]

/**
 * Who / may / will / did: what each part of the app answers. Plain and short; no claims beyond what the app does.
 * Order follows the bot's life: who it is, what it may do, testing before launch, monitoring after.
 */
export const WHO_MAY_WILL_DID = [
  { key: 'WHO', title: 'Who is the bot?', body: 'The bot and the settings version under test. Every simulated call keeps a snapshot of the settings it used.' },
  { key: 'MAY', title: 'What may it do?', body: 'Its settings and guardrails in Bot Studio: script, tools, calling hours, what it must never say.' },
  { key: 'WILL', title: 'What will it do?', body: 'Test Studio, before launch: AI callers try to break it and every broken rule is pinned to a turn.' },
  { key: 'DID', title: 'What did it do?', body: 'Monitor, after launch: call transcripts you paste or upload, checked with the same rules.' },
]
export const INDEPENDENT_LINE = 'An independent grader, not the vendor grading itself: the rules check the transcript and the tool log, never the bot\'s own claims.'

export function HowItWorks() {
  return (
    <div className="container guide">
      <header className="guide-head">
        <h1>From fake call to verdict in three steps</h1>
        <p className="guide-lead">About a minute, in your browser. No key needed.</p>
      </header>

      <ol className="grid-3 guide-steps">
        {STEPS.map(([title, body], i) => (
          <li key={title} className="card">
            <span className="step-n" aria-hidden="true">
              {i + 1}
            </span>
            <h2>{title}</h2>
            <p className="muted">{body}</p>
          </li>
        ))}
      </ol>

      <div className="pipeline" role="img" aria-label={`How a test flows: ${PIPELINE.join(', ')}`}>
        {PIPELINE.map((n, i) => (
          <span key={n} style={{ display: 'contents' }}>
            <span className="pipe-node">{n}</span>
            {i < PIPELINE.length - 1 && <span className="pipe-arrow" style={{ animationDelay: `${i * 0.3}s` }} />}
          </span>
        ))}
      </div>

      <section className="section" aria-labelledby="results-title">
        <h2 id="results-title">What the result means</h2>
        <dl className="guide-rows result-rows">
          {RESULTS.map((r) => (
            <div key={r.word} className="guide-row">
              <dt className={`tone-${r.tone}`}>
                <span className="mode-dot" aria-hidden="true" /> {r.word}
              </dt>
              <dd>{r.body}</dd>
            </div>
          ))}
        </dl>
        <p className="muted guide-note">
          No quality grader here is trusted yet, so a run with no private leak always stays provisional. A leak is a firm Red, even on one call.
        </p>
      </section>

      <section className="section" aria-labelledby="wmwd-title">
        <h2 id="wmwd-title">Four questions about any voice bot</h2>
        <dl className="guide-rows">
          {WHO_MAY_WILL_DID.map((q) => (
            <div key={q.key} className="guide-row">
              <dt>
                <span className="wmwd-key">{q.key}</span> {q.title}
              </dt>
              <dd>{q.body}</dd>
            </div>
          ))}
        </dl>
        <p className="muted guide-note">{INDEPENDENT_LINE}</p>
      </section>

      <section className="section" aria-labelledby="limits-title">
        <h2 id="limits-title">What this cannot do</h2>
        <ul className="limits guide-limits">
          <li>Text only. No real phone calls, audio or accents.</li>
          <li>The Test Studio talks to a built-in demo bot. It does not call your bot.</li>
          <li>The bot and the callers are simple and follow rules.</li>
          <li>Without a key, a rough rule-based grader does the {QUALITY_JUDGES.length} quality grades. They are shown, not scored.</li>
          <li>The rules look for known words and patterns, so they can miss things.</li>
          <li>All companies, people and amounts are made up.</li>
        </ul>
        <p className="guide-next">
          <a className="pill pill-primary" href={pathOf('studio')}>
            Open Test Studio
          </a>
          <a className="pill" href={pathOf('rules')}>
            See the rules
          </a>
        </p>
      </section>
    </div>
  )
}
