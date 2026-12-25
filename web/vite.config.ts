import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// In development, Vite sends these addresses to the API (`make api` or `make start`). In Docker,
// the API serves the built page itself, so both always share one address.
const api = 'http://localhost:8000'

export default defineConfig({
  plugins: [react()],
  server: { proxy: { '/regions': api, '/forecast': api, '/performance': api, '/history': api, '/scenario': api } },
  test: { environment: 'jsdom' },
})
