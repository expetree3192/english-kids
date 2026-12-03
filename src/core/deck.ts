/**
 * 牌組（deck）純邏輯：不 import React、不碰 DOM、不做時間相關運算。
 * 這一層可以獨立測（tests/deck.test.ts），所有不變式都用測試釘住。
 */
import type { Topic, Word } from './types';

/** 決定性亂數（mulberry32）：同一 seed 產生同一序列，讓洗牌結果可重現、可測。 */
export function mulberry32(seed: number): () => number {
  let state = seed >>> 0;
  return () => {
    state = (state + 0x6d2b79f5) >>> 0;
    let t = state;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** Fisher–Yates。不改動輸入陣列（純函數）。 */
export function shuffle<T>(items: readonly T[], rng: () => number): T[] {
  const result = [...items];
  for (let i = result.length - 1; i > 0; i -= 1) {
    const j = Math.floor(rng() * (i + 1));
    const a = result[i];
    const b = result[j];
    // noUncheckedIndexedAccess：明確檢查而不是用 ! 硬蓋
    if (a === undefined || b === undefined) {
      throw new Error(`shuffle: 索引超出範圍 i=${i} j=${j} len=${result.length}`);
    }
    result[i] = b;
    result[j] = a;
  }
  return result;
}

/** 某主題的牌組，依 level → id 排序（穩定，不受 CSV 列序影響）。 */
export function buildDeck(words: readonly Word[], topicId: string): Word[] {
  return words
    .filter((word) => word.topic === topicId)
    .sort((a, b) => (a.level - b.level) || a.id.localeCompare(b.id));
}

/** 主題 → 字數對照（不信任資料裡的 word_count，用實際牌組長度）。 */
export function countByTopic(words: readonly Word[]): Map<string, number> {
  const counts = new Map<string, number>();
  for (const word of words) {
    counts.set(word.topic, (counts.get(word.topic) ?? 0) + 1);
  }
  return counts;
}

/** 首頁要顯示的主題（依 order），並附上實際字數。 */
export function topicsWithCounts(topics: readonly Topic[], words: readonly Word[]): Topic[] {
  const counts = countByTopic(words);
  return [...topics]
    .sort((a, b) => a.order - b.order)
    .map((topic) => ({ ...topic, word_count: counts.get(topic.id) ?? 0 }));
}

/** 卡片模式的下一步：到底了就繞回第一張（小孩亂按不會卡住）。 */
export function nextIndex(current: number, length: number, delta: number): number {
  if (length <= 0) throw new Error('nextIndex: 牌組為空');
  return (((current + delta) % length) + length) % length;
}