import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'
import UnoCSS from 'unocss/vite'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const apiTarget =
    process.env.VITE_API_PROXY_TARGET ||
    env.VITE_API_PROXY_TARGET ||
    'http://127.0.0.1:8100'
  return {
    plugins: [vue(), UnoCSS()],
    resolve: { alias: { '@': new URL('./src', import.meta.url).pathname } },
    server: {
      port: 5173,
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
        '/health': apiTarget,
        '/version': apiTarget,
      },
    },
  }
})
