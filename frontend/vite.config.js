import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { readFileSync } from 'node:fs'
import { createHash } from 'node:crypto'

function offlineShell() {
  return {
    name: 'offline-shell',
    apply: 'build',
    generateBundle(_options, bundle) {
      const assets = Object.keys(bundle).filter(name => /\.(js|css|woff2?|png|jpg|jpeg|svg|webp)$/.test(name)).map(name => `/${name}`).sort();
      const version = createHash('sha256').update(JSON.stringify(assets)).digest('hex').slice(0, 16);
      this.emitFile({ type: 'asset', fileName: 'offline-assets.json', source: JSON.stringify(assets) });
      this.emitFile({ type: 'asset', fileName: 'sw.js', source: readFileSync(new URL('./public/sw.js', import.meta.url), 'utf8').replace('__BUILD_VERSION__', version) });
    },
  }
}

// dev only: where /api and /uploads go (VITE_API_TARGET=http://127.0.0.1:8001 npx vite)
const apiTarget = process.env.VITE_API_TARGET || 'http://127.0.0.1:8000'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), offlineShell()],
  // a Cloudflare quick tunnel (cloudflared tunnel --url ...) serves the app on *.trycloudflare.com
  preview: {
    allowedHosts: ['.trycloudflare.com'],
  },
  server: {
    host: '0.0.0.0',
    allowedHosts: ['.trycloudflare.com'],
    proxy: {
      '/api': {
        target: apiTarget,
        changeOrigin: true,
        ws: true, // /api/ws realtime socket
      },
      '/uploads': {
        target: apiTarget,
        changeOrigin: true,
      },
    },
  },
})
