import { defineConfig } from 'vitest/config';

/**
 * 核心邏輯（src/core、src/obs）用 node 環境即可，不需要 jsdom。
 * 這樣測試快、且強迫這些模組不能偷用 DOM（PLAN §4 依賴方向鐵律）。
 */
export default defineConfig({
  test: {
    environment: 'node',
    include: ['tests/**/*.test.ts'],
    reporters: 'verbose',
  },
  define: {
    __BUILD_ID__: JSON.stringify('test-build'),
  },
});