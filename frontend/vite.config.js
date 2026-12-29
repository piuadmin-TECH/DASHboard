import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// While you edit the screens, Vite serves them and passes /api calls to Python.
export default defineConfig({
  plugins: [react()],
  server: { port: 5173, proxy: { '/api': `http://127.0.0.1:${process.env.ALPHANODE_PORT || 8000}` } },
})
