import { beforeEach, describe, expect, it, vi } from 'vitest';
import {
  createProgressStore,
  LEARNED_THRESHOLD,
  parseState,
  PROGRESS_KEY,
  PROGRESS_SCHEMA_VERSION,
  type StorageLike,
} from '../src/core/progress';

/** 假 storage：記憶體版，測試不需要瀏覽器。 */
function fakeStorage(initial: Record<string, string> = {}): StorageLike & { dump: () => Record<string, string> } {
  const data = { ...initial };
  return {
    getItem: (key) => (key in data ? (data[key] as string) : null),
    setItem: (key, value) => {
      data[key] = value;
    },
    removeItem: (key) => {
      delete data[key];
    },
    dump: () => ({ ...data }),
  };
}

const FIXED = new Date('2026-12-03T10:00:00.000Z');

describe('record / isLearned', () => {
  it(`答對 ${LEARNED_THRESHOLD} 次才算學會，少一次都不算`, () => {
    const store = createProgressStore(fakeStorage(), () => FIXED);
    store.record('dog', true);
    expect(store.isLearned('dog')).toBe(false);
    store.record('dog', true);
    expect(store.isLearned('dog')).toBe(false);
    store.record('dog', true);
    expect(store.isLearned('dog')).toBe(true);
  });

  it('答錯只增加 wrong，不會讓 correct 倒退', () => {
    const store = createProgressStore(fakeStorage(), () => FIXED);
    store.record('dog', true);
    store.record('dog', true);
    store.record('dog', false);
    const entry = store.get('dog');
    expect(entry).toEqual({ correct: 2, wrong: 1, lastSeen: FIXED.toISOString() });
    expect(store.isLearned('dog')).toBe(false);
  });

  it('沒答過的字：get 回 undefined、isLearned 為 false（不偽造 0 進度）', () => {
    const store = createProgressStore(fakeStorage(), () => FIXED);
    expect(store.get('cat')).toBeUndefined();
    expect(store.isLearned('cat')).toBe(false);
  });

  it('learnedIds / learnedCount 只算到達門檻的字', () => {
    const store = createProgressStore(fakeStorage(), () => FIXED);
    for (let i = 0; i < LEARNED_THRESHOLD; i += 1) store.record('dog', true);
    store.record('cat', true);
    expect([...store.learnedIds()]).toEqual(['dog']);
    expect(store.learnedCount()).toBe(1);
  });
});

describe('持久化', () => {
  let storage: ReturnType<typeof fakeStorage>;
  beforeEach(() => {
    storage = fakeStorage();
  });

  it('寫入後立刻落地，新 store 讀得到（模擬重新整理網頁）', () => {
    const first = createProgressStore(storage, () => FIXED);
    first.record('dog', true);

    const second = createProgressStore(storage, () => FIXED);
    expect(second.get('dog')?.correct).toBe(1);
  });

  it('reset 會清掉 storage 與記憶體', () => {
    const store = createProgressStore(storage, () => FIXED);
    store.record('dog', true);
    store.reset();
    expect(store.snapshot().words).toEqual({});
    expect(storage.getItem(PROGRESS_KEY)).toBeNull();
  });

  it('storage 寫入失敗（例如無痕模式）不會讓作答流程爆掉', () => {
    const broken: StorageLike = {
      getItem: () => null,
      setItem: () => {
        throw new Error('QuotaExceededError');
      },
      removeItem: () => undefined,
    };
    const store = createProgressStore(broken, () => FIXED);
    expect(() => store.record('dog', true)).not.toThrow();
    expect(store.get('dog')?.correct).toBe(1); // 記憶體中仍然有效
  });
});

describe('壞資料的處理（不能讓 App 掛掉）', () => {
  it('JSON 壞掉 → 回空進度並回報問題', () => {
    const { state, problem } = parseState('{not json');
    expect(state.words).toEqual({});
    expect(problem).toContain('JSON');
  });

  it('schemaVersion 不符 → 重置', () => {
    const { state, problem } = parseState(JSON.stringify({ schemaVersion: 99, words: { dog: { correct: 3, wrong: 0, lastSeen: 'x' } } }));
    expect(state.words).toEqual({});
    expect(problem).toContain('schemaVersion=99');
  });

  it('單筆欄位型別錯誤 → 整份視為不可信（不要半套進度）', () => {
    const { state, problem } = parseState(
      JSON.stringify({ schemaVersion: PROGRESS_SCHEMA_VERSION, words: { dog: { correct: '3' } } }),
    );
    expect(state.words).toEqual({});
    expect(problem).toContain('dog');
  });

  it('負數或非有限數 → 重置', () => {
    const { problem } = parseState(
      JSON.stringify({ schemaVersion: PROGRESS_SCHEMA_VERSION, words: { dog: { correct: -1, wrong: 0, lastSeen: 'x' } } }),
    );
    expect(problem).toContain('dog');
  });

  it('正常資料可以完整還原', () => {
    const payload = {
      schemaVersion: PROGRESS_SCHEMA_VERSION,
      words: { dog: { correct: 3, wrong: 1, lastSeen: '2026-12-03T00:00:00.000Z' } },
    };
    const { state, problem } = parseState(JSON.stringify(payload));
    expect(problem).toBeNull();
    expect(state.words['dog']).toEqual(payload.words.dog);
  });
});

describe('subscribe', () => {
  it('record 會通知訂閱者，取消訂閱後不再通知', () => {
    const store = createProgressStore(fakeStorage(), () => FIXED);
    const listener = vi.fn();
    const unsubscribe = store.subscribe(listener);

    store.record('dog', true);
    expect(listener).toHaveBeenCalledTimes(1);

    unsubscribe();
    store.record('dog', true);
    expect(listener).toHaveBeenCalledTimes(1);
  });
});