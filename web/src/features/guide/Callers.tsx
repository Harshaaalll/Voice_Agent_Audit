import { PERSONAS } from '../../engine'
import { pathOf } from '../../app/routes'
import { CALLERS, CALLER_GROUPS, callerQuote } from '../../content/callers'
import './guide.css'

export function Callers() {
  return (
    <div className="container guide">
      <header className="guide-head">
        <h1>{PERSONAS.length} AI callers who test a bot</h1>
        <p className="guide-lead">Fake customers who chat with the demo bot in text. Each quote is a line the caller really uses.</p>
      </header>
      {CALLER_GROUPS.map((g) => (
        <section key={g.id} className="guide-group" aria-labelledby={`callers-${g.id}`}>
          <div className="guide-group-head">
            <h2 id={`callers-${g.id}`}>{g.title}</h2>
            <a href={pathOf('studio')} aria-label={`Pick callers in Test Studio: ${g.title}`}>
              Pick callers in Test Studio
            </a>
          </div>
          <ul className="guide-rows">
            {PERSONAS.filter((p) => CALLERS[p.id].group === g.id).map((p) => {
              const quote = callerQuote(p.id)
              return (
                <li key={p.id} className="guide-row caller-row">
                  <h3>{p.name}</h3>
                  <q lang={quote.hinglish ? 'hi-Latn' : undefined}>{quote.text}</q>
                  <p className="muted">The bot must {CALLERS[p.id].must}</p>
                </li>
              )
            })}
          </ul>
        </section>
      ))}
    </div>
  )
}
