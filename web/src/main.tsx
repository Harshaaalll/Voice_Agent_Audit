import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource-variable/inter'
import './ui/tokens.css'
import App from './App.tsx'
import { ErrorBoundary } from './app/ErrorBoundary'
import { installGlobalErrorHandlers } from './app/errorLog'

// Uncaught errors and failed promises go to a local, in-memory log (nothing is sent anywhere).
installGlobalErrorHandlers(window)

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ErrorBoundary>
      <App />
    </ErrorBoundary>
  </StrictMode>,
)
