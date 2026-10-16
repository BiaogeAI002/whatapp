import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import UnoCSS from 'unocss/vite'

export default defineConfig({
  plugins: [vue(), UnoCSS()],
  resolve: { alias: { '@': new URL('./src', import.meta.url).pathname } },
  server: {
    port: 5173,
    proxy: {
      '^/api/': {
        target: 'http://127.0.0.1:8100',
        changeOrigin: false,
        xfwd: false,
        configure(proxy) {
          proxy.on('proxyReq', (proxyReq, req) => {
            proxyReq.setHeader('x-wa-origin-host', req.headers.host ?? '')
          })
        },
      },
      '/health': 'http://127.0.0.1:8100',
      '/version': 'http://127.0.0.1:8100',
    },
  },
})
