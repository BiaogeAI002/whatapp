import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))

export default defineConfig({
  root: path.resolve(here, '..'),
  plugins: [vue()],
  resolve: {
    alias: [
      {
        find: '@wa/api-client',
        replacement: path.resolve(here, 'api-stub.ts'),
      },
      {
        find: /^.*\/auth\/authStore$/,
        replacement: path.resolve(here, 'auth-store-stub.ts'),
      },
    ],
  },
  server: {
    host: '127.0.0.1',
    port: 5274,
    strictPort: true,
  },
})
