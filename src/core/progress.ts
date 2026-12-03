/**
 * 學習進度（localStorage）。純邏輯 + 一個可注入的 storage，所以測試不需要瀏覽器。
 *
 * 設計約束：
 * 1. **壞資料不能讓 App 掛掉**：localStorage 可能被舊版本寫壞、被使用者手改。
 *    解析失敗 → 記 WARN、回空進度、下次寫入時覆蓋。這是唯一允許「吞掉例外」的地方，
 *    但必須留下 log 與可見狀態，不能靜靜地當沒事。
 * 2. **schemaVersion 要檢查**：未來改格式時舊資料要能被辨識並重置，而不是讀出半套欄位。
 * 3. 進度是「這個小孩的資產」：任何寫入都要立刻落地，不能只存在記憶體。
 */
import { warn } from '../obs/logger';

export const PROGRESS_KEY = 'kids-english/progress/v1';
export const PROGRESS_SCHEMA_VERSION = 1;
/** 答對幾次算「學會」（PLAN F6） */
export const LEARNED_THRESHOLD = 3;

export interface WordProgress {
  correct: number;
  wrong: number;
  /** ISO 時間字串，方便未來做間隔複習 */
  lastSeen: string;
}

export interface ProgressState {
  schemaVersion: number;
  words: Record<string, WordProgress>;
}

export interface StorageLike {
  getItem: (key: string) => string | null;
  setItem: (key: string, value: string) => void;
  removeItem: (key: string) => void;
}

export interface ProgressStore {
  snapshot: () => ProgressState;
  record: (wordId: string, correct: boolean) => ProgressState;
  get: (wordId: string) => WordProgress | undefined;
  isLearned: (wordId: string) => boolean;
  learnedIds: () => Set<string>;
  learnedCount: () => number;
  reset: () => void;
  subscribe: (listener: (state: ProgressState) => void) => () => void;
}

function emptyState(): ProgressState {
  return { schemaVersion: PROGRESS_SCHEMA_VERSION, words: {} };
}

function isWordProgress(value: unknown): value is WordProgress {
  if (typeof value !== 'object' || value === null) return false;
  const candidate = value as Partial<WordProgress>;
  return (
    typeof candidate.correct === 'number' &&
    typeof candidate.wrong === 'number' &&
    typeof candidate.lastSeen === 'string' &&
    Number.isFinite(candidate.correct) &&
    Number.isFinite(candidate.wrong) &&
    candidate.correct >= 0 &&
    candidate.wrong >= 0
  );
}

/** 讀進來就驗形狀：任何一筆壞掉就整份當作不可信（寧可重置，不要半套進度）。 */
export function parseState(raw: string | null): { state: ProgressState; problem: string | null } {
  if (raw === null || raw === '') return { state: emptyState(), problem: null };

  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return { state: emptyState(), problem: 'JSON 解析失敗' };
  }

  if (typeof parsed !== 'object' || parsed === null) {
    return { state: emptyState(), problem: '不是物件' };
  }
  const candidate = parsed as Partial<ProgressState>;
  if (candidate.schemaVersion !== PROGRESS_SCHEMA_VERSION) {
    return { state: emptyState(), problem: `schemaVersion=${String(candidate.schemaVersion)} 非預期` };
  }
  if (typeof candidate.words !== 'object' || candidate.words === null) {
    return { state: emptyState(), problem: '缺少 words' };
  }

  const words: Record<string, WordProgress> = {};
  for (const [wordId, value] of Object.entries(candidate.words)) {
    if (!isWordProgress(value)) {
      return { state: emptyState(), problem: `單字 ${wordId} 的進度格式錯誤` };
    }
    words[wordId] = {
      correct: Math.floor(value.correct),
      wrong: Math.floor(value.wrong),
      lastSeen: value.lastSeen,
    };
  }
  return { state: { schemaVersion: PROGRESS_SCHEMA_VERSION, words }, problem: null };
}

export function createProgressStore(
  storage: StorageLike,
  now: () => Date = () => new Date(),
): ProgressStore {
  const loaded = parseState(storage.getItem(PROGRESS_KEY));
  if (loaded.problem) {
    warn('Data', 'PROGRESS-RESET', '進度資料無法解讀，已重置', { problem: loaded.problem });
  }

  let state: ProgressState = loaded.state;
  const listeners = new Set<(state: ProgressState) => void>();

  function persist(): void {
    try {
      storage.setItem(PROGRESS_KEY, JSON.stringify(state));
    } catch (err) {
      // 例如無痕模式配額耗盡：明確記錄，不讓整個作答流程失敗
      warn('Data', 'PROGRESS-SAVE-FAIL', '進度無法寫入 localStorage', {
        reason: err instanceof Error ? err.name : String(err),
      });
    }
  }

  function emit(): void {
    for (const listener of listeners) listener(state);
  }

  return {
    snapshot: () => state,

    record(wordId, correct): ProgressState {
      const previous = state.words[wordId];
      const entry: WordProgress = {
        correct: (previous?.correct ?? 0) + (correct ? 1 : 0),
        wrong: (previous?.wrong ?? 0) + (correct ? 0 : 1),
        lastSeen: now().toISOString(),
      };
      state = { ...state, words: { ...state.words, [wordId]: entry } };
      persist();
      emit();
      return state;
    },

    get: (wordId) => state.words[wordId],

    isLearned: (wordId) => (state.words[wordId]?.correct ?? 0) >= LEARNED_THRESHOLD,

    learnedIds(): Set<string> {
      const ids = new Set<string>();
      for (const [wordId, entry] of Object.entries(state.words)) {
        if (entry.correct >= LEARNED_THRESHOLD) ids.add(wordId);
      }
      return ids;
    },

    learnedCount(): number {
      return this.learnedIds().size;
    },

    reset(): void {
      state = emptyState();
      try {
        storage.removeItem(PROGRESS_KEY);
      } catch {
        // 移除失敗不影響記憶體中的重置；下次寫入仍會覆蓋
      }
      emit();
    },

    subscribe(listener): () => void {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
  };
}