import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

/**
 * base 必須是 '/english-kids/'：
 * GitHub Pages 會把網站掛在 https://expetree3192.github.io/english-kids/ 子路徑下。
 * 本機 `npm run dev` 也用同一個 base（網址為 http://localhost:5173/english-kids/），
 * 讓「路徑一律相對」的邏輯在開發與上線兩邊走同一條程式碼 — 見 PLAN §2.3 子路徑鐵律。
 */
export default defineConfig({
  base: '/english-kids/',
  plugins: [react(), tailwindcss()],
  define: {
    __BUILD_ID__: JSON.stringify(new Date().toISOString()),
  },
  server: {
    port: 5173,
    strictPort: true,
  },
});