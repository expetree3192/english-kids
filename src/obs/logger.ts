/**
 * 觀測層（obs）：全站唯一的 log 出口。
 *
 * 為什麼獨立成一層：`core/` 必須是純函數、不碰 DOM（PLAN §4 依賴方向鐵律），
 * 但 log 天生要寫 console 與 window。所以把 I/O 集中在 `src/obs/`，
 * 依賴方向是「任何層 → obs」，obs 不 import 任何業務模組。
 *
 * 格式（固定，供自動化 grep）：
 *   [HH:MM:SS.mmm][Area][TAG] message {"key":value}
 *
 * 設計約束：
 * 1. logger 本身永遠不得 throw（否則 debug code 會讓 app 掛掉）。
 *    唯一的 catch 在 safeJson/emit，且會回傳可見的標記字串，不是靜默失敗。
 * 2. 環形緩衝保留最後 500 筆，掛在 window.__kidsDiag 上，
 *    讓瀏覽器自動化（CDP / Playwright）能一次取回結構化證據，不必解析 console 文字。
 * 3. 捕捉 window error / unhandledrejection → 「log 裡沒有 ERROR 行」才成為可驗證的事實。
 */

export type LogLevel = 'DEBUG' | 'INFO' | 'WARN' | 'ERROR';

/** 只允許這幾個 Area，避免 tag 命名漂移導致 grep 失效。 */
export type LogArea = 'App' | 'UI' | 'Core' | 'Data' | 'Audio';

export interface LogEntry {
  ts: string;
  level: LogLevel;
  area: LogArea;
  tag: string;
  msg: string;
  data?: unknown;
}

export interface LogStats {
  total: number;
  byLevel: Record<LogLevel, number>;
  byTag: Record<string, number>;
}

export interface DiagSnapshot {
  buildId: string;
  base: string;
  href: string;
  userAgent: string;
  stats: LogStats;
  entries: LogEntry[];
  errors: LogEntry[];
}

const RING_CAPACITY = 500;

/** 可移除閘門：把 ENABLED 設 false 即可靜音（呼叫點保留，不必全站刪 log）。 */
const ENABLED: boolean = true;
/** DEBUG 級別閘門：診斷期 true，交付前可關掉只留 INFO 以上。 */
const DEBUG_ENABLED: boolean = true;

const ring: LogEntry[] = [];
const counts: LogStats = { total: 0, byLevel: { DEBUG: 0, INFO: 0, WARN: 0, ERROR: 0 }, byTag: {} };

declare const __BUILD_ID__: string;

export function buildId(): string {
  // 測試環境（vitest define）與未注入時都不得 throw。
  return typeof __BUILD_ID__ === 'string' ? __BUILD_ID__ : 'unknown';
}

export function baseUrl(): string {
  return import.meta.env.BASE_URL;
}

function pad(n: number, width = 2): string {
  return String(n).padStart(width, '0');
}

function stamp(d: Date = new Date()): string {
  return `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}.${pad(d.getMilliseconds(), 3)}`;
}

function safeJson(value: unknown): string {
  try {
    const json = JSON.stringify(value);
    return json === undefined ? String(value) : json;
  } catch (err) {
    // 刻意的 catch：logger 不能因循環參照而炸掉 app。回傳可見標記，不是靜默。
    return `"<unserializable:${err instanceof Error ? err.name : 'unknown'}>"`;
  }
}

/** 純函數：entry → 單行 log。抽出來讓測試能驗格式而不必攔 console。 */
export function formatEntry(entry: LogEntry): string {
  const head = `[${entry.ts}][${entry.area}][${entry.tag}]`;
  const body = `${head} ${entry.msg}`;
  return entry.data === undefined ? body : `${body} ${safeJson(entry.data)}`;
}

export function log(level: LogLevel, area: LogArea, tag: string, msg: string, data?: unknown): void {
  if (!ENABLED) return;
  if (level === 'DEBUG' && !DEBUG_ENABLED) return;

  const entry: LogEntry = data === undefined
    ? { ts: stamp(), level, area, tag, msg }
    : { ts: stamp(), level, area, tag, msg, data };

  ring.push(entry);
  if (ring.length > RING_CAPACITY) ring.shift();

  counts.total += 1;
  counts.byLevel[level] += 1;
  const key = `${area}:${tag}`;
  counts.byTag[key] = (counts.byTag[key] ?? 0) + 1;

  const line = formatEntry(entry);
  switch (level) {
    case 'ERROR':
      console.error(line);
      break;
    case 'WARN':
      console.warn(line);
      break;
    default:
      console.log(line);
  }
}

export function debug(area: LogArea, tag: string, msg: string, data?: unknown): void {
  log('DEBUG', area, tag, msg, data);
}
export function info(area: LogArea, tag: string, msg: string, data?: unknown): void {
  log('INFO', area, tag, msg, data);
}
export function warn(area: LogArea, tag: string, msg: string, data?: unknown): void {
  log('WARN', area, tag, msg, data);
}
export function error(area: LogArea, tag: string, msg: string, data?: unknown): void {
  log('ERROR', area, tag, msg, data);
}

export function dumpLogs(): string[] {
  return ring.map(formatEntry);
}

export function dumpEntries(): LogEntry[] {
  return [...ring];
}

export function getLogStats(): LogStats {
  return {
    total: counts.total,
    byLevel: { ...counts.byLevel },
    byTag: { ...counts.byTag },
  };
}

/** 清空緩衝與計數（測試與「重跑一輪驗收」用）。 */
export function clearLogs(): void {
  ring.length = 0;
  counts.total = 0;
  counts.byLevel = { DEBUG: 0, INFO: 0, WARN: 0, ERROR: 0 };
  counts.byTag = {};
}

let handlersInstalled = false;

/** 把未捕捉的例外也納入證據鏈：有 ERROR 行才是壞，沒有才能宣稱健康。 */
export function installGlobalHandlers(): void {
  if (handlersInstalled) return;
  if (typeof window === 'undefined') return;
  handlersInstalled = true;

  window.addEventListener('error', (event: ErrorEvent) => {
    error('App', 'UNCAUGHT', 'window error', {
      message: event.message,
      source: `${event.filename}:${event.lineno}:${event.colno}`,
    });
  });

  window.addEventListener('unhandledrejection', (event: PromiseRejectionEvent) => {
    const reason: unknown = event.reason;
    error('App', 'UNHANDLED-REJECTION', 'promise rejected', {
      reason: reason instanceof Error ? `${reason.name}: ${reason.message}` : safeJson(reason),
    });
  });

  info('App', 'HOOKS', 'global error handlers installed');
}

declare global {
  interface Window {
    __kidsLogs?: () => string[];
    __kidsDiag?: () => DiagSnapshot;
  }
}

if (typeof window !== 'undefined') {
  window.__kidsLogs = dumpLogs;
  window.__kidsDiag = (): DiagSnapshot => ({
    buildId: buildId(),
    base: baseUrl(),
    href: window.location.href,
    userAgent: window.navigator.userAgent,
    stats: getLogStats(),
    entries: dumpEntries(),
    errors: ring.filter((e) => e.level === 'ERROR'),
  });
}