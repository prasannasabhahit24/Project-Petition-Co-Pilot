import React from 'react'
import { createRoot } from 'react-dom/client'
import App from './App.jsx'
import { initInstall, registerServiceWorker } from './install'
import './styles.css'

initInstall() // before rendering: the browser's install prompt event can arrive very early
if (import.meta.env.PROD) {
  registerServiceWorker({ onUpdate: () => window.dispatchEvent(new Event('petition-app-updated')) })
}

createRoot(document.getElementById('root')).render(<App />)
