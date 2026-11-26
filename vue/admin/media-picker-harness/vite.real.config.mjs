import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
const apiTarget = process.env.VITE_API_PROXY_TARGET || 'http://127.0.0.1:8100'

export default defineConfig({
  root: path.resolve(here, '..'),
  plugins: [vue()],
  resolve: {
    alias: [
      {
        find: /^.*\/auth\/authStore$/,
        replacement: path.resolve(here, 'auth-store-stub.ts'),
      },
    ],
  },
  server: {
    host: '127.0.0.1',
    port: Number(process.env.HARNESS_FE_PORT ?? 5275),
    strictPort: true,
    proxy: {
      '^/api/': {
        target: apiTarget,
        changeOrigin: false,
        xfwd: false,
        configure(proxy) {
          proxy.on('proxyReq', (proxyReq, req) => {
            proxyReq.setHeader('x-wa-origin-host', req.headers.host ?? '')
          })
        },
      },
    },
  },
})
