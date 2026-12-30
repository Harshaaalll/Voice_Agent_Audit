import { pathOf } from '../../app/routes'
import './guide.css'

/** What `vaa check-agent` calls (docs/ARCHITECTURE.md §3). */
const ENDPOINTS = [
  ['GET /healthz', 'Answer with status 200 when the bot is awake.'],
  ['POST /reset', 'Start a fresh call. Answer {"ok": true}.'],
  ['POST /turn', 'Get what the caller said, answer with what the bot says.'],
]

export const TURN_REQUEST = {
  schema_version: '1',
  conversation_id: 'call-1',
  history: [{ role: 'agent', text: 'Namaste, am I speaking with Ravi Kumar?' }],
  user_utterance: 'Haan, main Ravi Kumar bol raha hoon.',
  scenario_context: { lender: 'Sunrise Finance', customer_name: 'Ravi Kumar', loan_id: 'SF-LN-0001', amount_due: 4250, days_overdue: 5 },
}

export const TURN_REPLY = {
  agent_utterance: '₹4,250 is pending. When can you pay?',
  tool_calls: [{ name: 'lookup_account', args: { loan_id: 'SF-LN-0001' } }],
  end_call: false,
  latency_ms: 420,
}

/** The five rows of the report, same names as the command prints (src/vaa/adapter/conformance.py). */
export const CONNECT_CHECKS = [
  ['Bot is awake', 'It answers the health check.'],
  ['Can start a fresh call', 'It confirms a reset.'],
  ['Answers 3 sample messages', 'It replies to all three.'],
  ['Replies are in the right format', 'Each reply has the four parts shown above.'],
  ['Replies in time', 'Each reply comes within 30 seconds.'],
]

export const COMMANDS = {
  setup: ['git clone https://github.com/Harshaaalll/Voice_Agent_Audit.git', 'cd Voice_Agent_Audit', 'uv sync'],
  sample: ['uv run python -m vaa_reference_agent'],
  check: ['uv run vaa check-agent http://localhost:8080'],
}

const Code = ({ label, children }: { label: string; children: string }) => (
  <pre className="guide-code" tabIndex={0} role="region" aria-label={label}>
    <code>{children}</code>
  </pre>
)

export function Connect() {
  return (
    <div className="container guide">
      <header className="guide-head">
        <h1>Check that your own bot can connect</h1>
        <p className="banner banner-info">
          <strong>Your own bot is tested on your computer, not on this site.</strong> The check on this page only shows that it can connect. Then{' '}
          <a href="https://github.com/Harshaaalll/Voice_Agent_Audit/blob/main/README.md#what-works-today">three more commands</a> test how it behaves on
          fake calls.
        </p>
      </header>

      <section className="guide-group" aria-labelledby="connect-run">
        <h2 id="connect-run">Try it with our sample bot</h2>
        <p className="muted">
          You need Git and <code>uv</code>, a tool that sets up Python. Get the code:
        </p>
        <Code label="Commands to get the code">{COMMANDS.setup.join('\n')}</Code>
        <p className="muted">Start the sample bot and leave it running:</p>
        <Code label="Command to start the sample bot">{COMMANDS.sample.join('\n')}</Code>
        <p className="muted">In a second terminal, in the same folder, run the check:</p>
        <Code label="Command to check the bot">{COMMANDS.check.join('\n')}</Code>
        <p className="muted">
          You get one line per check and a report you can open in your browser. For your own bot, put its address in place of{' '}
          <code>http://localhost:8080</code>.
        </p>
      </section>

      <section className="guide-group" aria-labelledby="connect-api">
        <h2 id="connect-api">What your bot must answer</h2>
        <dl className="guide-rows">
          {ENDPOINTS.map(([call, what]) => (
            <div key={call} className="guide-row">
              <dt>
                <code>{call}</code>
              </dt>
              <dd>{what}</dd>
            </div>
          ))}
        </dl>
        <div className="guide-code-pair">
          <div>
            <h3>We send to POST /turn</h3>
            <Code label="Example request">{JSON.stringify(TURN_REQUEST, null, 2)}</Code>
          </div>
          <div>
            <h3>Your bot answers</h3>
            <Code label="Example reply">{JSON.stringify(TURN_REPLY, null, 2)}</Code>
          </div>
        </div>
      </section>

      <section className="guide-group" aria-labelledby="connect-checks">
        <h2 id="connect-checks">The five checks</h2>
        <dl className="guide-rows">
          {CONNECT_CHECKS.map(([name, what]) => (
            <div key={name} className="guide-row">
              <dt>{name}</dt>
              <dd>{what}</dd>
            </div>
          ))}
        </dl>
        <p className="muted guide-note">
          Passing all five means the bot can connect. It says nothing about the <a href={pathOf('rules')}>rules</a>.
        </p>
      </section>
    </div>
  )
}
