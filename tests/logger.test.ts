import { beforeEach, describe, expect, it } from 'vitest';
import {
  clearLogs,
  dumpEntries,
  dumpLogs,
  formatEntry,
  getLogStats,
  log,
  type LogEntry,
} from '../src/obs/logger';

const FIXED_TS = '09:05:07.123';

function entry(over: Partial<LogEntry> = {}): LogEntry {
  return { ts: FIXED_TS, level: 'INFO', area: 'App', tag: 'BOOT', msg: 'hello', ...over };
}

describe('logger 格式契約', () => {
  it('無 data 時只輸出三段落，不留尾隨空白', () => {
    expect(formatEntry(entry())).toBe('[09:05:07.123][App][BOOT] hello');
  });

  it('有 data 時接上緊湊 JSON', () => {
    expect(formatEntry(entry({ data: { a: 1 } }))).toBe('[09:05:07.123][App][BOOT] hello {"a":1}');
  });

  it('循環參照不會讓 logger 炸掉，而是回傳可見標記', () => {
    const circular: Record<string, unknown> = {};
    circular['self'] = circular;
    const line = formatEntry(entry({ data: circular }));
    expect(line).toContain('<unserializable:TypeError>');
  });
});

describe('logger 緩衝與統計', () => {
  beforeEach(() => {
    clearLogs();
  });

  it('環形緩衝上限 500，只留最後 500 筆', () => {
    for (let i = 0; i < 600; i += 1) {
      log('INFO', 'Core', 'FILL', `line-${i}`);
    }
    const logs = dumpLogs();
    expect(logs).toHaveLength(500);
    expect(logs[0]).toContain('line-100');
    expect(logs[499]).toContain('line-599');
  });

  it('統計數量等於實際輸出筆數（total 與 byLevel 對帳）', () => {
    log('DEBUG', 'Core', 'A', 'd');
    log('INFO', 'Core', 'A', 'i');
    log('WARN', 'Audio', 'B', 'w');
    log('ERROR', 'Data', 'C', 'e');

    const stats = getLogStats();
    expect(stats.total).toBe(4);
    expect(stats.byLevel).toEqual({ DEBUG: 1, INFO: 1, WARN: 1, ERROR: 1 });
    expect(stats.byTag).toEqual({ 'Core:A': 2, 'Audio:B': 1, 'Data:C': 1 });
    expect(dumpEntries()).toHaveLength(4);
  });

  it('clearLogs 同時清空緩衝與計數', () => {
    log('INFO', 'Core', 'A', 'x');
    clearLogs();
    expect(dumpLogs()).toHaveLength(0);
    expect(getLogStats().total).toBe(0);
    expect(getLogStats().byTag).toEqual({});
  });

  it('每行都符合可被 grep 的固定格式', () => {
    log('INFO', 'Data', 'LOAD', 'words loaded', { count: 100 });
    const pattern = /^\[\d{2}:\d{2}:\d{2}\.\d{3}\]\[(App|UI|Core|Data|Audio)\]\[[A-Z0-9-]+\] .+$/;
    for (const line of dumpLogs()) {
      expect(line).toMatch(pattern);
    }
  });
});