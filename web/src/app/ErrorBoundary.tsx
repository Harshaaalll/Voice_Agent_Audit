import { Component, Suspense, lazy, type ErrorInfo, type ReactNode } from 'react'
import { formatReport, getErrors, logError, type ErrorEntry } from './errorLog'

type ScreenProps = { entry: ErrorEntry | null; report: string; onReload: () => void; onHome: () => void }

const currentPage = () => (typeof window !== 'undefined' ? window.location.hash || '/' : '/')

/** Bare-bones error screen: shown while the full one loads, or instead of it if loading fails (e.g. offline). */
export function PlainErrorScreen(props: ScreenProps) {
  return (
    <div className="container error-screen" role="alert">
      <h1>Something went wrong</h1>
      <p className="muted">The page hit an error it could not recover from. Reloading usually fixes it.</p>
      <div className="error-actions">
        <button type="button" className="pill pill-primary" onClick={props.onReload}>
          Reload
        </button>
        <button type="button" className="pill pill-ghost" onClick={props.onHome}>
          Go home
        </button>
      </div>
      <pre className="error-details">{props.report}</pre>
    </div>
  )
}

const LazyErrorScreen = lazy(() =>
  import('./errorUi').then(
    (m) => ({ default: m.ErrorScreen }),
    () => ({ default: PlainErrorScreen }),
  ),
)

interface BoundaryState {
  entry: ErrorEntry | null
  failed: boolean
}

/** Top-level error boundary: a friendly screen instead of a blank page. The error is recorded in the local log only. */
export class ErrorBoundary extends Component<{ children?: ReactNode }, BoundaryState> {
  state: BoundaryState = { entry: null, failed: false }

  static getDerivedStateFromError(): Partial<BoundaryState> {
    return { failed: true }
  }

  componentDidCatch(error: unknown, info: ErrorInfo) {
    this.setState({ entry: logError(error, 'render', info.componentStack ?? undefined) })
  }

  reload = () => {
    window.location.reload()
  }

  home = () => {
    window.location.hash = '#/'
    window.location.reload()
  }

  render() {
    if (!this.state.failed) return this.props.children
    const props = { entry: this.state.entry, report: formatReport(getErrors(), currentPage()), onReload: this.reload, onHome: this.home }
    return (
      <Suspense fallback={<PlainErrorScreen {...props} />}>
        <LazyErrorScreen {...props} />
      </Suspense>
    )
  }
}

