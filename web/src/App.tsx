import { Suspense, lazy, useEffect, useReducer, useState, type ReactNode } from 'react'
import { AnimatePresence, MotionConfig, motion, useReducedMotion } from 'motion/react'
import { Header, Footer } from './app/Header'
import { useErrors } from './app/errorLog'
import { useHasKey } from './app/keyStore'
import { useNavigation } from './app/navigation'
import { ALL_ROUTES, type PageId } from './app/routes'
import {
  clearSavedData,
  initialTheme,
  saveReduceMotion,
  saveTheme,
  savedReduceMotion,
  setTourDone,
  tourDone,
  type Theme,
} from './app/prefs'
import { Landing } from './features/landing/Landing'
import { useStudio, type StudioController } from './features/studio/useStudio'
import { externalLabel, noFlaws } from './features/studio/studioState'

// Studio's screens (setup, player, results) load on first visit, keeping the landing bundle under 500 kB.
const Studio = lazy(() => import('./features/studio/Studio').then((m) => ({ default: m.Studio })))
const BotStudioPage = lazy(() => import('./app/BotStudioPage'))
const MonitorPage = lazy(() => import('./app/MonitorPage'))
const HowItWorks = lazy(() => import('./features/guide/HowItWorks').then((m) => ({ default: m.HowItWorks })))
const Callers = lazy(() => import('./features/guide/Callers').then((m) => ({ default: m.Callers })))
const Rules = lazy(() => import('./features/guide/Rules').then((m) => ({ default: m.Rules })))
const Checklist = lazy(() => import('./features/checklist/Checklist').then((m) => ({ default: m.Checklist })))
const Connect = lazy(() => import('./features/guide/Connect').then((m) => ({ default: m.Connect })))
// Hidden page for the project owner. Its chats load with it and with no other page.
const LabelPage = lazy(() => import('./app/LabelPage'))
const NotFound = lazy(() => import('./app/NotFound').then((m) => ({ default: m.NotFound })))
const ErrorNotice = lazy(() => import('./app/errorUi').then((m) => ({ default: m.ErrorNotice })))
const PageLoading = () => (
  <div className="container empty" role="status">
    Loading…
  </div>
)
import { flawsOn, verdictImproved } from './features/studio/studioBasics'
// Opened on demand: kept out of the main bundle.
const SettingsDrawer = lazy(() => import('./features/settings/SettingsDrawer').then((m) => ({ default: m.SettingsDrawer })))
const Tour = lazy(() => import('./features/tour/Tour').then((m) => ({ default: m.Tour })))
import { TOUR_CLOSED, tourReducer, tourView, type TourAction, type TourContext } from './features/tour/tourModel'
import { ReduceMotionContext } from './ui/motion'

const GUIDE: Partial<Record<PageId, ReactNode>> = { how: <HowItWorks />, callers: <Callers />, rules: <Rules />, checklist: <Checklist />, connect: <Connect />, label: <LabelPage /> }

export function tourContext(ctl: StudioController): TourContext {
  const s = ctl.state
  const result = s.run.result
  return {
    quickDemoApplied: flawsOn(s.flaws).length > 0,
    running: s.run.status === 'running',
    runsDone: s.runsDone,
    hasFailure: !!result && result.conversations.some((c) => c.checks.some((x) => !x.passed)),
    flawsOn: flawsOn(s.flaws).length,
    improved: !!result && !!s.previous && verdictImproved(s.previous.result.verdict, result.verdict),
  }
}

export default function App() {
  const [theme, setTheme] = useState<Theme>(initialTheme)
  const [reduceToggle, setReduceToggle] = useState<boolean>(savedReduceMotion)
  const osReduce = useReducedMotion() ?? false
  const reduce = osReduce || reduceToggle
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [tour, tourDispatch] = useReducer(tourReducer, TOUR_CLOSED)
  const { route, missing, go } = useNavigation(() => tourDispatch({ type: 'start' }))
  const [toast, setToast] = useState<string | null>(null)
  const live = useHasKey()
  const hasErrors = useErrors().length > 0
  const ctl = useStudio()
  const [visited, setVisited] = useState<PageId[]>([])
  useEffect(() => {
    if (route !== 'notfound') setVisited((v) => (v.includes(route) ? v : [...v, route]))
  }, [route])

  // first visit to the studio starts the tour
  useEffect(() => {
    if (route === 'studio' && !tour.open && !tourDone()) tourDispatch({ type: 'start' })
  }, [route]) // eslint-disable-line react-hooks/exhaustive-deps
  // Seen once it has started, so a refresh in the middle does not start it again.
  useEffect(() => {
    if (tour.open) setTourDone()
  }, [tour.open])

  useEffect(() => {
    saveTheme(theme)
  }, [theme])

  useEffect(() => {
    if (typeof document !== 'undefined') document.documentElement.dataset.reduceMotion = String(reduce)
  }, [reduce])

  useEffect(() => {
    if (!toast) return
    const t = setTimeout(() => setToast(null), 6000)
    return () => clearTimeout(t)
  }, [toast])

  const closeTour = () => {
    setTourDone()
    tourDispatch({ type: 'skip' })
  }

  const ctx = tourContext(ctl)
  const view = tourView(tour, ctx)

  const act = (a: TourAction) => {
    switch (a) {
      case 'next':
        tourDispatch({ type: 'next' })
        if (tour.step >= 5) closeTour()
        return
      case 'quickDemo':
        ctl.dispatch({ type: 'quickDemo' })
        break
      case 'run':
        ctl.run()
        break
      case 'openFailing': {
        const r = ctl.state.run.result
        const cfg = ctl.state.run.config
        if (r && cfg)
          // the results view model loads with the Studio screen; it is already there when the tour gets here
          void import('./features/studio/viewModel').then(({ buildIssues }) => {
            const first = buildIssues(r, cfg, ctl.state.scenarios)[0]
            if (first) ctl.dispatch({ type: 'open', conversationId: first.example.conversationId, turn: first.example.turn })
          })
        break
      }
      case 'fixAndRerun':
        ctl.run({ flaws: noFlaws() })
        break
      case 'finish':
        closeTour()
        setToast('Nice. Now try other practice flaws or callers, or draft scenarios from your own policy.')
        return
    }
    tourDispatch({ type: 'acted', action: a, runsDone: ctl.state.runsDone })
  }

  const startTour = () => {
    go('studio')
    tourDispatch({ type: 'start' })
  }

  return (
    <ReduceMotionContext.Provider value={reduce}>
      <MotionConfig reducedMotion={reduce ? 'always' : 'user'}>
        <a href="#main" className="skip-link" onClick={(e) => { e.preventDefault(); document.getElementById('main')?.focus() }}>
          Skip to main content
        </a>
        <Header route={route} theme={theme} live={live} onTheme={() => setTheme(theme === 'dark' ? 'light' : 'dark')} onSettings={() => setSettingsOpen(true)} />
        <main id="main" tabIndex={-1} style={{ outline: 'none' }}>
          {/* Pages stay mounted once visited (hidden when not active), so Bot Studio edits and Monitor results survive navigation. */}
          {ALL_ROUTES.map((r) => r.id)
            .filter((r) => r === route || visited.includes(r))
            .map((r) => (
              <div key={r} hidden={r !== route} className="page" data-page={r}>
                {r === 'landing' && <Landing onStartTour={startTour} />}
                {r === 'studio' && (
                  <Suspense fallback={<PageLoading />}>
                    <Studio ctl={ctl} />
                  </Suspense>
                )}
                {r === 'bot' && (
                  <Suspense fallback={<PageLoading />}>
                    <BotStudioPage
                      onRunInTestStudio={(cfg, meta) => {
                        go('studio')
                        ctl.runWithConfig(cfg, externalLabel(meta))
                      }}
                    />
                  </Suspense>
                )}
                {r === 'monitor' && (
                  <Suspense fallback={<PageLoading />}>
                    <MonitorPage />
                  </Suspense>
                )}
                {GUIDE[r] && <Suspense fallback={<PageLoading />}>{GUIDE[r]}</Suspense>}
              </div>
            ))}
          {route === 'notfound' && (
            <div className="page" data-page="notfound">
              <Suspense fallback={<PageLoading />}>
                <NotFound path={missing} />
              </Suspense>
            </div>
          )}
        </main>
        <Footer />
        {route === 'studio' && tour.open && (
          <Suspense fallback={null}>
            <Tour view={view} modalOpen={settingsOpen} onAct={act} onBack={() => tourDispatch({ type: 'back' })} onSkip={closeTour} />
          </Suspense>
        )}
        <AnimatePresence>
          {settingsOpen && (
            <Suspense key="settings" fallback={null}>
            <SettingsDrawer
              open={settingsOpen}
              onClose={() => setSettingsOpen(false)}
              reduceMotion={reduceToggle}
              onReduceMotion={(on) => {
                setReduceToggle(on)
                saveReduceMotion(on)
              }}
              onClearData={() => {
                clearSavedData()
                setReduceToggle(false)
                setToast('Saved preferences and key cleared.')
              }}
            />
            </Suspense>
          )}
        </AnimatePresence>
        {hasErrors && (
          <Suspense fallback={null}>
            <ErrorNotice />
          </Suspense>
        )}
        {toast && (
          <motion.div className="toast" role="status" initial={reduce ? { opacity: 0 } : { opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }}>
            {toast}{' '}
            <button type="button" className="link-btn" onClick={() => setToast(null)} aria-label="Dismiss">
              ✕
            </button>
          </motion.div>
        )}
      </MotionConfig>
    </ReduceMotionContext.Provider>
  )
}
