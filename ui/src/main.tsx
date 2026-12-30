import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './styles/app.css'
import App from './App'
import { tellUnsaved } from './api'

history.replaceState(null, '', '/')      // the session cookie is set; the token need not stay visible
tellUnsaved(false)                       // a page that was loaded again holds no text

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
