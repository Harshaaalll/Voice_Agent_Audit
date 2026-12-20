// Motion presets (DESIGN §1.3).
import { createContext, useContext } from 'react'

export const ease = [0.22, 1, 0.36, 1] as const
export const easeInOut = [0.65, 0, 0.35, 1] as const
export const spring = { type: 'spring', stiffness: 420, damping: 32 } as const
export const springSoft = { type: 'spring', stiffness: 220, damping: 26 } as const
export const fadeUp = { initial: { opacity: 0, y: 12 }, animate: { opacity: 1, y: 0 }, transition: { duration: 0.32, ease } }

/** true when the OS asks for reduced motion OR the in-app toggle is on. */
export const ReduceMotionContext = createContext(false)
export const useReduce = () => useContext(ReduceMotionContext)
