import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Dev proxy keeps API and SPA same-origin, exactly like production where
// FastAPI serves the built dist. No CORS config needed anywhere.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://127.0.0.1:8080',
    },
  },
  build: {
    outDir: 'dist',
  },
})
