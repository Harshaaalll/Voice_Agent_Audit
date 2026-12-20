import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { motion } from 'motion/react'
import { ease, useReduce } from '../../ui/motion'
import { escapeSkipsTour, type TourAction, type TourView } from './tourModel'
import { placePopover, scrollTargetTop, type Rect } from './placement'

const PAD = 8

function measure(target: string): Rect | null {
  if (typeof document === 'undefined') return null
  const el = document.querySelector<HTMLElement>(`[data-tour="${target}"]`)
  if (!el) return null
  const r = el.getBoundingClientRect()
  return { top: r.top - PAD, left: r.left - PAD, width: r.width + PAD * 2, height: r.height + PAD * 2 }
}

export function Tour(props: { view: TourView; modalOpen?: boolean; onAct: (a: TourAction) => void; onBack: () => void; onSkip: () => void }) {
  const reduce = useReduce()
  const { view } = props
  const [rect, setRect] = useState<Rect | null>(null)
  const popRef = useRef<HTMLDivElement>(null)

  useLayoutEffect(() => {
    const el = document.querySelector<HTMLElement>(`[data-tour="${view.target}"]`)
    if (el) {
      // Put the target's top just under the header so the popover has room below (or docks at the bottom if the target is taller than the screen).
      const header = document.querySelector<HTMLElement>('.header')?.offsetHeight ?? 64
      window.scrollTo({ top: scrollTargetTop(el.getBoundingClientRect().top + window.scrollY, header), behavior: reduce ? 'auto' : 'smooth' })
    }
    let raf = 0
    const update = () => {
      cancelAnimationFrame(raf)
      raf = requestAnimationFrame(() => setRect(measure(view.target)))
    }
    update()
    const t = setTimeout(update, 450)
    const t2 = setTimeout(update, 900)
    window.addEventListener('resize', update)
    window.addEventListener('scroll', update, true)
    return () => {
      clearTimeout(t)
      clearTimeout(t2)
      cancelAnimationFrame(raf)
      window.removeEventListener('resize', update)
      window.removeEventListener('scroll', update, true)
    }
  }, [view.target, view.step, reduce])

  useEffect(() => {
    popRef.current?.focus()
  }, [view.step])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (escapeSkipsTour(e.key, !!props.modalOpen)) props.onSkip()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [props])

  const vw = typeof window !== 'undefined' ? window.innerWidth : 1280
  const vh = typeof window !== 'undefined' ? window.innerHeight : 800
  const pos = placePopover(rect, vw, vh, 320, popRef.current?.offsetHeight ?? 240)
  const tr = reduce ? { duration: 0 } : { duration: 0.36, ease }

  return (
    <>
      {rect ? (
        <motion.div className="tour-hole" aria-hidden="true" initial={false} animate={{ top: rect.top, left: rect.left, width: rect.width, height: rect.height }} transition={tr} />
      ) : (
        <div className="backdrop" style={{ zIndex: 'var(--z-tour)' as unknown as number }} aria-hidden="true" />
      )}
      <motion.div
        ref={popRef}
        className="tour-pop"
        role="dialog"
        aria-modal="false"
        aria-labelledby="tour-title"
        tabIndex={-1}
        initial={false}
        animate={{ top: pos.top, left: pos.left }}
        transition={tr}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && view.canAct && e.target === popRef.current) props.onAct(view.action)
        }}
      >
        <div className="subtle">
          Step {view.step} / {view.total}
        </div>
        <h3 id="tour-title">{view.title}</h3>
        <p>{view.body}</p>
        {view.waiting && (
          <p className="subtle" role="status" style={{ marginTop: 8 }}>
            {view.waiting}
          </p>
        )}
        <div className="tour-actions">
          <button type="button" className="link-btn" onClick={props.onSkip}>
            Skip tour
          </button>
          <span className="row">
            {view.canBack && (
              <button type="button" className="pill pill-sm" onClick={props.onBack}>
                Back
              </button>
            )}
            <button type="button" className="pill pill-sm pill-primary" disabled={!view.canAct} onClick={() => props.onAct(view.action)}>
              {view.primaryLabel}
            </button>
          </span>
        </div>
      </motion.div>
    </>
  )
}
