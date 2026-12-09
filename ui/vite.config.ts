import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// The FastAPI app runs on 8000 by default. Override with VITE_API_TARGET when it runs elsewhere.
const API_TARGET = process.env.VITE_API_TARGET ?? 'http://127.0.0.1:8000'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    strictPort: true,
    // same-origin calls in dev: no preflight, no CORS dependency, and the browser's cookies stay out of it
    proxy: {
      '/api': {
        target: API_TARGET,
        changeOrigin: false,
      },
    },
  },
})
