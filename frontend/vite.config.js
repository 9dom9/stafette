import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// Entwicklung: `npm run dev` (Port 5173) leitet /api an das Backend auf Port 8000 weiter.
// Auslieferung: `npm run build` schreibt nach dist/ – das Backend liefert diesen Ordner mit aus.
export default defineConfig({
  plugins: [react()],
  server: { port: 5173, proxy: { '/api': 'http://127.0.0.1:8000' } },
  build: { outDir: 'dist', sourcemap: false, target: 'es2020' },
});
