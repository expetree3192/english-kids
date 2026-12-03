import { useCallback, useEffect, useRef, useState } from 'react';
import { baseUrl, buildId, debug, dumpLogs, error, info, warn } from './obs/logger';

/**
 * Task 1 的骨架驗收頁：不是最終 UI，目的是證明
 * 「Vite dev/build 可用 + React 會渲染 + Tailwind 有作用 + themed log 有訊號」。
 * 真正的畫面在 Task 9/10（Home / Topic / CardDeck / Quiz）取代此檔內容。
 */
export default function App(): React.JSX.Element {
  const [taps, setTaps] = useState(0);
  const [lastLine, setLastLine] = useState('—');
  const mountCount = useRef(0);

  useEffect(() => {
    mountCount.current += 1;
    info('UI', 'MOUNT', 'App mounted', { mountCount: mountCount.current });
    return () => {
      info('UI', 'UNMOUNT', 'App unmounted', { mountCount: mountCount.current });
    };
  }, []);

  useEffect(() => {
    debug('UI', 'STATE', 'taps changed', { taps });
  }, [taps]);

  const emitAllLevels = useCallback((): void => {
    debug('UI', 'PROBE-DEBUG', 'debug level probe', { taps });
    info('UI', 'PROBE-INFO', 'info level probe', { taps });
    warn('UI', 'PROBE-WARN', 'warn level probe', { taps });
    error('UI', 'PROBE-ERROR', 'error level probe (刻意觸發，用來驗證擷取管線)', { taps });

    const lines = dumpLogs();
    setLastLine(lines[lines.length - 1] ?? '(empty)');
    setTaps((prev) => prev + 1);
  }, [taps]);

  return (
    <main className="min-h-dvh bg-amber-50 px-5 py-8 text-slate-800">
      <div className="mx-auto w-full max-w-xl space-y-6">
        <header className="space-y-1">
          <h1 className="text-3xl font-extrabold tracking-tight text-amber-700">
            英文單字圖卡
          </h1>
          <p className="text-base text-slate-500">Kids English — Task 1 骨架驗收頁</p>
        </header>

        <section className="rounded-3xl bg-white p-5 shadow-sm ring-1 ring-amber-200">
          <h2 className="mb-2 text-lg font-bold">渲染與樣式</h2>
          <p className="text-base leading-relaxed">
            看到這張卡片＝Vite 已啟動、React 已掛載、Tailwind 已生效。
          </p>
          <dl className="mt-3 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
            <dt className="text-slate-500">BASE_URL</dt>
            <dd className="font-mono break-all">{baseUrl()}</dd>
            <dt className="text-slate-500">BUILD_ID</dt>
            <dd className="font-mono break-all">{buildId()}</dd>
          </dl>
        </section>

        <section className="rounded-3xl bg-white p-5 shadow-sm ring-1 ring-amber-200">
          <h2 className="mb-2 text-lg font-bold">Themed debug log 探針</h2>
          <p className="mb-3 text-base leading-relaxed">
            按一次會寫入 DEBUG / INFO / WARN / ERROR 四行，證明 log 管線可被擷取。
          </p>
          <button
            type="button"
            onClick={emitAllLevels}
            className="min-h-14 w-full rounded-2xl bg-amber-500 px-6 text-lg font-bold text-white active:bg-amber-600"
          >
            寫入 4 個等級的 log（已按 {taps} 次）
          </button>
          <p className="mt-3 font-mono text-xs break-all text-slate-500">最後一行：{lastLine}</p>
        </section>

        <section className="rounded-3xl bg-amber-100 p-5 text-sm leading-relaxed text-amber-900">
          <strong>已知現象：</strong>開發模式下 React StrictMode 會讓元件掛載兩次，
          所以 log 會看到 <code>MOUNT → UNMOUNT → MOUNT</code>，這是正常的，正式 build 不會。
        </section>
      </div>
    </main>
  );
}