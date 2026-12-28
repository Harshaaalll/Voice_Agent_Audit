import { useCallback, useEffect, useMemo, useReducer, useRef } from 'react'
import { getKey } from '../../app/keyStore'
import { deepClone, type BotConfig } from '../../engine'
import { botConfigFor, configHash, initialStudioState, noFlaws, selectedScenarios, studioReducer, type StudioAction, type StudioState } from './studioState'
import { RunCancelled, startRun, type RunHandle } from './runner'

export interface StudioController {
  state: StudioState
  dispatch: (a: StudioAction) => void
  run: (override?: Partial<Pick<StudioState, 'flaws' | 'external'>>) => void
  /** Use a config from Bot Studio and run the current selection with it. */
  runWithConfig: (config: BotConfig, label: string) => void
  stop: () => void
  currentConfigHash: string
}

/** Builds a controller around any state (used by tests to smoke-render with a finished result). */
export function staticController(state: StudioState): StudioController {
  return { state, dispatch: () => {}, run: () => {}, runWithConfig: () => {}, stop: () => {}, currentConfigHash: configHash(botConfigFor(state)) }
}

export function useStudio(): StudioController {
  const [state, dispatch] = useReducer(studioReducer, undefined, initialStudioState)
  const stateRef = useRef(state)
  stateRef.current = state
  const handle = useRef<RunHandle | null>(null)
  const runId = useRef(0)

  const stop = useCallback(() => {
    if (!handle.current) return
    handle.current.cancel()
    handle.current = null
    // Show the restored state at once; the engine's rejection for this id is then ignored.
    dispatch({ type: 'runStopped', id: runId.current })
  }, [])

  const run = useCallback((override?: Partial<Pick<StudioState, 'flaws' | 'external'>>) => {
    handle.current?.cancel()
    const s = { ...stateRef.current, ...(override ?? {}) }
    if (override?.flaws) dispatch({ type: 'setFlaws', flaws: override.flaws })
    const scenarios = selectedScenarios(s)
    if (!s.personas.length || !scenarios.length) return
    const config = botConfigFor(s)
    const id = ++runId.current
    const key = getKey()
    dispatch({
      type: 'runStarted',
      id,
      total: s.personas.length * scenarios.length * s.epochs,
      configHash: configHash(config),
      config,
      mode: key ? 'live' : 'simulated',
    })
    const h = startRun({
      personas: s.personas,
      scenarios,
      epochs: s.epochs,
      config,
      apiKey: key,
      onConversation: (conversation, done) => dispatch({ type: 'runProgress', id, conversation, done }),
      onGeminiStopped: (why) => dispatch({ type: 'geminiStopped', id, why }),
    })
    handle.current = h
    h.promise.then(
      (result) => {
        if (handle.current === h) handle.current = null
        dispatch({ type: 'runDone', id, result })
      },
      (e: unknown) => {
        if (e instanceof RunCancelled) dispatch({ type: 'runStopped', id })
        else dispatch({ type: 'runFailed', id, error: 'Something went wrong while running the calls. Your settings are safe.' })
      },
    )
  }, [])

  const runWithConfig = useCallback(
    (config: BotConfig, label: string) => {
      dispatch({ type: 'useExternal', config, label })
      const external = { config: deepClone(config), label }
      run({ external, flaws: { ...noFlaws(), ...config.flaws } })
    },
    [run],
  )

  useEffect(() => () => handle.current?.cancel(), [])

  const currentConfigHash = useMemo(() => configHash(botConfigFor(state)), [state])
  return { state, dispatch, run, runWithConfig, stop, currentConfigHash }
}
