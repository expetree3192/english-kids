import { describe, expect, it } from 'vitest';
import { mulberry32 } from '../src/core/deck';
import { buildQuizRound, isCorrect, makeQuestion, MIN_CHOICES } from '../src/core/quiz';
import type { Word } from '../src/core/types';

function word(id: string, topic: string): Word {
  return {
    id,
    word: id,
    pos: 'noun',
    zh: id,
    topic,
    level: 1,
    image: { type: 'emoji', value: '🐶' },
    example: null,
    ipa: null,
    note: null,
    audio: { normal: `audio/words/${id}.mp3`, slow: `audio/words/${id}.slow.mp3` },
  };
}

const ANIMALS = ['dog', 'cat', 'ant', 'bee', 'fox'].map((id) => word(id, 'animals'));
const FOOD = ['apple', 'bread', 'cake'].map((id) => word(id, 'food'));
const POOL = [...ANIMALS, ...FOOD];

describe('makeQuestion 的不變式', () => {
  it('選項恆為 4 個、id 不重複、一定含答案', () => {
    const rng = mulberry32(1);
    for (let i = 0; i < 200; i += 1) {
      const q = makeQuestion(POOL, rng);
      expect(q.choices).toHaveLength(MIN_CHOICES);
      const ids = q.choices.map((c) => c.id);
      expect(new Set(ids).size).toBe(MIN_CHOICES);
      expect(ids).toContain(q.answer.id);
      expect(q.kind).toBe('listen-pick-image');
    }
  });

  it('同一個 seed → 完全相同的題目（答案與選項順序都一樣）', () => {
    const a = makeQuestion(POOL, mulberry32(2026));
    const b = makeQuestion(POOL, mulberry32(2026));
    expect(a.answer.id).toBe(b.answer.id);
    expect(a.choices.map((c) => c.id)).toEqual(b.choices.map((c) => c.id));
  });

  it('題庫不足 4 個字 → 爆錯而不是回殘缺題', () => {
    const tiny = [word('dog', 'animals'), word('cat', 'animals')];
    expect(() => makeQuestion(tiny, mulberry32(1))).toThrow(/至少需要 4 個/);
  });

  it('重複的單字（同 id）不會被算成兩個選項', () => {
    const duplicated = [word('dog', 'animals'), word('dog', 'animals'), word('cat', 'animals')];
    expect(() => makeQuestion(duplicated, mulberry32(1))).toThrow(/至少需要 4 個/);
  });

  it('distractorTopic：干擾項全部來自同主題（該主題字夠多時）', () => {
    const rng = mulberry32(7);
    for (let i = 0; i < 50; i += 1) {
      const q = makeQuestion(POOL, rng, { distractorTopic: 'animals' });
      const distractors = q.choices.filter((c) => c.id !== q.answer.id);
      expect(distractors).toHaveLength(MIN_CHOICES - 1);
      expect(distractors.every((c) => c.topic === 'animals')).toBe(true);
    }
  });

  it('distractorTopic：該主題字不夠時會從其他主題補滿 4 個', () => {
    const rng = mulberry32(11);
    // animals 只有 2 個字，湊不出 3 個同主題干擾項
    const pool = [word('dog', 'animals'), word('cat', 'animals'), ...FOOD];
    const q = makeQuestion(pool, rng, { distractorTopic: 'animals' });
    expect(q.choices).toHaveLength(MIN_CHOICES);
    expect(new Set(q.choices.map((c) => c.id)).size).toBe(MIN_CHOICES);
    const distractors = q.choices.filter((c) => c.id !== q.answer.id);
    expect(distractors).toHaveLength(MIN_CHOICES - 1);
  });

  it('不修改傳入的題庫', () => {
    const before = POOL.map((w) => w.id);
    makeQuestion(POOL, mulberry32(3));
    expect(POOL.map((w) => w.id)).toEqual(before);
  });
});

describe('buildQuizRound', () => {
  it('同一輪不會問同一個字兩次', () => {
    const round = buildQuizRound(POOL, 5, mulberry32(5), { distractorTopic: 'animals' });
    expect(round).toHaveLength(5);
    expect(new Set(round.map((q) => q.answer.id)).size).toBe(5);
  });

  it('題數超過題庫大小時，最多出到題庫數量', () => {
    const round = buildQuizRound(POOL, 99, mulberry32(9));
    expect(round).toHaveLength(POOL.length);
  });

  it('題數不是正整數 → 爆錯', () => {
    expect(() => buildQuizRound(POOL, 0, mulberry32(1))).toThrow(/正整數/);
    expect(() => buildQuizRound(POOL, 2.5, mulberry32(1))).toThrow(/正整數/);
  });

  it('同 seed 的一輪題目可重現（測試與「重玩」都要能重現）', () => {
    const a = buildQuizRound(POOL, 4, mulberry32(42));
    const b = buildQuizRound(POOL, 4, mulberry32(42));
    expect(a.map((q) => q.answer.id)).toEqual(b.map((q) => q.answer.id));
  });
});

describe('isCorrect', () => {
  it('只有點到答案才算對', () => {
    const q = makeQuestion(POOL, mulberry32(1));
    expect(isCorrect(q, q.answer.id)).toBe(true);
    const wrong = q.choices.find((c) => c.id !== q.answer.id);
    expect(wrong).toBeDefined();
    expect(isCorrect(q, wrong?.id ?? '')).toBe(false);
  });
});