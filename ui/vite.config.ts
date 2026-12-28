import { fileURLToPath } from 'node:url'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  // Fonts and pictures stay files: the page may not load data: fonts.
  build: { outDir: '../marks/ui', emptyOutDir: true, assetsInlineLimit: 0, chunkSizeWarningLimit: 900 },
})
