import { useEffect, useRef, useState } from 'react'
import { motion } from 'motion/react'
import type { Theme } from './prefs'
import { ROUTES, pageOf, type PageRoute, type Route } from './routes'
import { spring } from '../ui/motion'

const GROUPS = [
  { title: 'Learn', pages: ROUTES.filter((r) => r.group === 'learn') },
  { title: 'Use', pages: ROUTES.filter((r) => r.group === 'use') },
]

export function Header(props: {
  route: Route
  theme: Theme
  live: boolean
  onTheme: () => void
  onSettings: () => void
}) {
  const mode = props.live ? 'Live' : 'Simulated'
  const [open, setOpen] = useState(false)
  const header = useRef<HTMLElement>(null)
  const menuButton = useRef<HTMLButtonElement>(null)

  useEffect(() => setOpen(false), [props.route])
  useEffect(() => {
    if (!open) return
    const onPointer = (e: PointerEvent) => {
      if (!header.current?.contains(e.target as Node)) setOpen(false)
    }
    // Capture phase: Esc belongs to the open menu, not also to the page or the tour under it.
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      e.stopPropagation()
      setOpen(false)
      menuButton.current?.focus()
    }
    // The menu button is hidden from this width up (tokens.css), so the menu must not stay open behind it.
    const wide = window.matchMedia('(min-width: 1024px)')
    const onWide = () => setOpen(false)
    wide.addEventListener('change', onWide)
    document.addEventListener('pointerdown', onPointer)
    window.addEventListener('keydown', onKey, true)
    return () => {
      wide.removeEventListener('change', onWide)
      document.removeEventListener('pointerdown', onPointer)
      window.removeEventListener('keydown', onKey, true)
    }
  }, [open])

  const link = (l: PageRoute) => ({ href: l.path, 'aria-current': props.route === l.id ? ('page' as const) : undefined })

  return (
    <header
      className="header"
      ref={header}
      onBlur={(e) => {
        if (e.relatedTarget && !e.currentTarget.contains(e.relatedTarget)) setOpen(false)
      }}
    >
      <div className="container header-inner">
        <a className="brand" href="/" aria-label="Voice Agent Audit home">
          <span className="brand-dot" aria-hidden="true" />
          <span className="brand-text">Voice Agent Audit</span>
        </a>
        <span className="header-page">{props.route === 'notfound' ? 'Page not found' : pageOf(props.route).label}</span>
        <nav className="nav" aria-label="Main">
          {ROUTES.map((l) => (
            <a key={l.id} {...link(l)} aria-label={l.label}>
              <span className="nav-full">{l.label}</span>
              <span className="nav-short">{l.short}</span>
              {props.route === l.id && <motion.span layoutId="nav-underline" className="nav-underline" transition={spring} />}
            </a>
          ))}
        </nav>
        <div className="header-actions">
          <button
            type="button"
            className={`badge mode-badge ${props.live ? 'badge-accent' : 'badge-info'}`}
            onClick={props.onSettings}
            title="Open settings"
            aria-label={`Mode: ${mode}. Open settings`}
          >
            <span className="mode-dot" aria-hidden="true" />
            {mode}
          </button>
          <button type="button" className="icon-btn settings-btn" onClick={props.onSettings} aria-label="Settings">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
              <circle cx="12" cy="12" r="3" />
              <path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z" />
            </svg>
          </button>
          <button
            type="button"
            className="pill pill-sm theme-btn"
            onClick={props.onTheme}
            aria-label={props.theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
          >
            <span aria-hidden="true">{props.theme === 'dark' ? '☾' : '☀'}</span>
            <span className="theme-word" aria-hidden="true">
              {props.theme === 'dark' ? 'Dark' : 'Light'}
            </span>
          </button>
          <button
            type="button"
            ref={menuButton}
            className="pill menu-btn"
            aria-expanded={open}
            aria-controls="menu-sheet"
            onClick={() => setOpen(!open)}
          >
            Menu
          </button>
        </div>
      </div>
      <div id="menu-sheet" className="menu-sheet" hidden={!open}>
        <div className="container">
          <nav aria-label="Menu">
            {GROUPS.map((g) => (
              <div key={g.title} className="menu-group" role="group" aria-labelledby={`menu-${g.title}`}>
                <p id={`menu-${g.title}`} className="menu-title">
                  {g.title}
                </p>
                {g.pages.map((l) => (
                  <a key={l.id} {...link(l)} onClick={() => setOpen(false)}>
                    {l.label}
                  </a>
                ))}
              </div>
            ))}
          </nav>
          <button
            type="button"
            className="menu-settings"
            onClick={() => {
              setOpen(false)
              // the drawer hands focus back to whatever had it, so leave it on a button that stays on screen
              menuButton.current?.focus()
              props.onSettings()
            }}
          >
            Settings <span className={`badge ${props.live ? 'badge-accent' : 'badge-info'}`}>{mode}</span>
          </button>
        </div>
      </div>
    </header>
  )
}

export function Footer() {
  return (
    <footer className="footer">
      <div className="container">
        <nav className="footer-nav" aria-label="All pages">
          {ROUTES.map((r) => (
            <a key={r.id} href={r.path}>
              {r.label}
            </a>
          ))}
        </nav>
        Fictional data. Runs in your browser.{' '}
        <a href="/privacy.html">Privacy &amp; terms</a> ·{' '}
        <a href="https://github.com/Harshaaalll/Voice_Agent_Audit" target="_blank" rel="noopener noreferrer">
          Source on GitHub
        </a>{' '}
        · Built by{' '}
        <a href="https://harshal-portfolio-umber.vercel.app/" target="_blank" rel="noopener noreferrer">
          Harshal → portfolio
        </a>
      </div>
    </footer>
  )
}
