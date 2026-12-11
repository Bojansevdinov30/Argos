import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    // With `npm run dev`, the API runs on its own: `uv run uvicorn --factory api.app:create_app`.
    proxy: { '/api': 'http://127.0.0.1:8000' },
  },
})
