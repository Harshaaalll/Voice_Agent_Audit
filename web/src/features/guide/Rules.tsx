import { CHECK_NAMES } from '../../engine'
import { pathOf } from '../../app/routes'
import { RULES, RULE_GROUPS } from '../../content/rules'
import './guide.css'

/** Rules in page order: group by group, in the engine's order inside a group. */
const GROUPS = RULE_GROUPS.map((g) => ({ ...g, checks: CHECK_NAMES.filter((c) => RULES[c].group === g.id) }))
const ORDER = GROUPS.flatMap((g) => g.checks)

export function Rules() {
  return (
    <div className="container guide">
      <header className="guide-head">
        <h1>{CHECK_NAMES.length} rules, checked on every call</h1>
        <p className="guide-lead">If a rule has nothing to test, it shows n/a and is not scored.</p>
      </header>
      {GROUPS.map((g) => (
        <section key={g.id} className="guide-group" aria-labelledby={`rules-${g.id}`}>
          <div className="guide-group-head">
            <h2 id={`rules-${g.id}`} className={g.id === 'red' ? 'tone-bad' : undefined}>
              {g.title}
            </h2>
            <p className="muted">{g.intro}</p>
          </div>
          <ol className="guide-rows" start={ORDER.indexOf(g.checks[0]!) + 1}>
            {g.checks.map((c) => (
              <li key={c} className="guide-row rule-row">
                <details>
                  <summary>
                    <span className="rule-n tabular" aria-hidden="true">
                      {ORDER.indexOf(c) + 1}
                    </span>
                    <span>
                      <strong>{RULES[c].name}</strong>
                      <span className="rule-plain">{RULES[c].plain}</span>
                    </span>
                  </summary>
                  <dl>
                    <dt>How we check</dt>
                    <dd>{RULES[c].howWeCheck}</dd>
                    <dt>How to fix it</dt>
                    <dd>{RULES[c].howToFix}</dd>
                  </dl>
                </details>
              </li>
            ))}
          </ol>
        </section>
      ))}
      <p className="guide-next">
        <a className="pill pill-primary" href={pathOf('studio')}>
          See them in Test Studio
        </a>
      </p>
    </div>
  )
}
