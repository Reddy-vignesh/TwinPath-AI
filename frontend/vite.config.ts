import { copyFileSync, mkdirSync } from 'node:fs'
import { join } from 'node:path'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// https://vite.dev/config/
export default defineConfig({
  plugins: [
    react(),
    {
      name: 'static-route-entrypoints',
      // Production static hosting does not rewrite direct requests to the SPA.
      writeBundle({ dir }) {
        if (!dir) return
        for (const route of ['login', 'dashboard', 'profile', 'careers', 'recommendations', 'twin', 'simulation', 'salary']) {
          const folder = join(dir, route)
          mkdirSync(folder, { recursive: true })
          copyFileSync(join(dir, 'index.html'), join(folder, 'index.html'))
        }
      },
    },
  ],
  server: {
    allowedHosts: ['localhost', '127.0.0.1'],
    proxy: {
      '/api': {
        target: process.env.VITE_API_PROXY_TARGET || 'http://127.0.0.1:8000',
        changeOrigin: true,
        secure: false,
      }
    }
  },
  build: {
    chunkSizeWarningLimit: 1000
  }
})
