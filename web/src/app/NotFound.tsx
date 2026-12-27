import { routeHash } from './prefs'

/** Shown for an unknown hash route such as "#/nope". */
export function NotFound(props: { path: string }) {
  return (
    <div className="container not-found">
      <p className="eyebrow">404</p>
      <h1>Page not found</h1>
      <p className="muted">
        There is no page at <code>{props.path}</code>. It may have moved, or the link has a typo.
      </p>
      <nav className="not-found-links" aria-label="Pages">
        <a className="pill pill-primary" href={routeHash('landing')}>
          Go home
        </a>
        <a className="pill pill-ghost" href={routeHash('studio')}>
          Test Studio
        </a>
        <a className="pill pill-ghost" href={routeHash('bot')}>
          Bot Studio
        </a>
        <a className="pill pill-ghost" href={routeHash('monitor')}>
          Monitor
        </a>
      </nav>
    </div>
  )
}
