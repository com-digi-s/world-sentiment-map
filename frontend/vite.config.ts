import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// When running Vite inside Docker, "localhost" would point to the Vite container.
// Allow overriding the backend target via env so docker-compose dev can proxy to
// the backend service name (e.g. http://backend:8000).
const backendHttp = process.env.VITE_BACKEND_HTTP || 'http://localhost:8000'
const backendWs = process.env.VITE_BACKEND_WS || 'ws://localhost:8000'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': backendHttp,
      '/ws': {
        target: backendWs,
        ws: true
      }
    }
  }
})
