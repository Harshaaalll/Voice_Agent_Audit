import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource-variable/inter'
import './ui/tokens.css'
import App from './App.tsx'
import { ErrorBoundary } from './app/ErrorBoundary'
import { installGlobalErrorHandlers } from './app/errorLog'
import { replaceOldAddress } from './app/navigation'

// Uncaught errors and failed promises go to a local, in-memory log (nothing is sent anywhere).
installGlobalErrorHandlers(window)

// Shared links from before the site had real pages ("/#/studio") get their new address before anything renders.
replaceOldAddress()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ErrorBoundary>
      <App />
    </ErrorBoundary>
  </StrictMode>,
)
