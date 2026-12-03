import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import App from './App';
import './styles/index.css';
import { baseUrl, buildId, info, installGlobalHandlers } from './obs/logger';

installGlobalHandlers();

info('App', 'BOOT', 'booting', {
  buildId: buildId(),
  base: baseUrl(),
  href: window.location.href,
});

const rootElement = document.getElementById('root');
if (!rootElement) {
  // fail-fast：不要讓 React 在 undefined 上炸出看不懂的錯誤
  throw new Error('[App][BOOT] #root not found in index.html — render aborted');
}

createRoot(rootElement).render(
  <StrictMode>
    <App />
  </StrictMode>,
);

info('App', 'BOOT', 'render() called', { strictMode: true });