import { motion } from 'motion/react'
import type { Route, Theme } from './prefs'
import { routeHash } from './prefs'
import { spring } from '../ui/motion'

export function Header(props: {
  route: Route
  theme: Theme
  live: boolean
  onTheme: () => void
  onSettings: () => void
}) {
  const links: { route: Route; label: string; short: string }[] = [
    { route: 'landing', label: 'Home', short: 'Home' },
    { route: 'studio', label: 'Test Studio', short: 'Test' },
    { route: 'bot', label: 'Bot Studio', short: 'Bot' },
    { route: 'monitor', label: 'Monitor', short: 'Monitor' },
  ]
  return (
    <header className="header">
      <div className="container header-inner">
        <a className="brand" href="#/" aria-label="Voice Agent Audit home">
          <span className="brand-dot" aria-hidden="true" />
          <span className="brand-text">Voice Agent Audit</span>
        </a>
        <nav className="nav" aria-label="Main">
          {links.map((l) => (
            <a
              key={l.route}
              href={routeHash(l.route)}
              aria-current={props.route === l.route ? 'page' : undefined}
              aria-label={l.label}
              className={l.route === 'landing' ? 'hide-xs' : undefined}
            >
              <span className="hide-sm">{l.label}</span>
              <span className="show-sm" aria-hidden="true">
                {l.short}
              </span>
              {props.route === l.route && <motion.span layoutId="nav-underline" className="nav-underline" transition={spring} />}
            </a>
          ))}
        </nav>
        <div className="header-actions">
          <button
            type="button"
            className={`badge mode-badge ${props.live ? 'badge-accent' : 'badge-info'}`}
            onClick={props.onSettings}
            title="Open settings"
            aria-label={`Mode: ${props.live ? 'Live, Gemini' : 'Simulated'}. Open settings`}
          >
            <span className="mode-dot" aria-hidden="true" />
            <span className="hide-sm">{props.live ? 'Live · Gemini' : 'Simulated'}</span>
          </button>
          <button type="button" className="icon-btn" onClick={props.onSettings} aria-label="Settings">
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
            <span className="hide-sm" aria-hidden="true">
              {props.theme === 'dark' ? 'Dark' : 'Light'}
            </span>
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
