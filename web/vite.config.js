import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 3000,
    proxy: {
      '/agent': 'http://localhost:8000',
      '/health': 'http://localhost:8000',
      '/commands': 'http://localhost:8000',
      '/conversations': 'http://localhost:8000',
      '/blur': 'http://localhost:8000',
      '/shares': 'http://localhost:8000',
      '/people': 'http://localhost:8000',
      '/rooms': 'http://localhost:8000',
      '/push': 'http://localhost:8000',
      '/api/s': 'http://localhost:8000',
    },
  },
})
