import { ROUTES } from './routes'

/** Shown for an unknown address inside the app, such as "/#/nope". A mistyped path gets the server's 404.html. */
export function NotFound(props: { path: string }) {
  return (
    <div className="container not-found">
      <p className="eyebrow">404</p>
      <h1>Page not found</h1>
      <p className="muted">
        There is no page at <code>{props.path}</code>. It may have moved, or the link has a typo.
      </p>
      <nav className="not-found-links" aria-label="Pages">
        {ROUTES.map((r) => (
          <a key={r.id} className={`pill ${r.id === 'landing' ? 'pill-primary' : 'pill-ghost'}`} href={r.path}>
            {r.id === 'landing' ? 'Go home' : r.label}
          </a>
        ))}
      </nav>
    </div>
  )
}
