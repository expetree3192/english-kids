import { describe, expect, it } from 'vitest';
import { buildDeck, countByTopic, mulberry32, nextIndex, shuffle, topicsWithCounts } from '../src/core/deck';
import type { Topic, Word } from '../src/core/types';

function word(id: string, topic: string, level = 1): Word {
  return {
    id,
    word: id,
    pos: 'noun',
    zh: id,
    topic,
    level,
    image: { type: 'emoji', value: '🐶' },
    example: null,
    ipa: null,
    note: null,
    audio: { normal: `audio/words/${id}.mp3`, slow: `audio/words/${id}.slow.mp3` },
  };
}

function topic(id: string, order: number): Topic {
  return {
    id, name_en: id, name_zh: id, emoji: '🐾',
    image: { type: 'emoji', value: '🐾' }, order, word_count: 0,
  };
}

const WORDS: Word[] = [
  word('dog', 'animals'),
  word('cat', 'animals'),
  word('apple', 'food'),
  word('ant', 'animals', 2),
];

describe('buildDeck', () => {
  it('只取指定主題，並依 level → id 排序（不沿用輸入順序）', () => {
    const deck = buildDeck(WORDS, 'animals');
    expect(deck.map((w) => w.id)).toEqual(['cat', 'dog', 'ant']);
  });

  it('未知主題回傳空陣列而不是丟錯', () => {
    expect(buildDeck(WORDS, 'space')).toEqual([]);
  });

  it('不改動輸入陣列', () => {
    const input = [...WORDS];
    buildDeck(input, 'animals');
    expect(input.map((w) => w.id)).toEqual(WORDS.map((w) => w.id));
  });
});

describe('mulberry32 + shuffle', () => {
  it('兩個獨立的產生器、同一個 seed → 序列完全相同', () => {
    const first = mulberry32(42);
    const second = mulberry32(42);
    const a = [first(), first(), first()];
    const b = [second(), second(), second()];
    expect(a).toEqual(b);
    expect(new Set(a).size).toBe(3); // 不是每次都吐同一個值
  });

  it('不同 seed → 序列不同', () => {
    const a = mulberry32(1);
    const b = mulberry32(2);
    expect([a(), a()]).not.toEqual([b(), b()]);
  });

  it('洗牌不改變長度、不重複、不遺漏元素', () => {
    const ids = WORDS.map((w) => w.id);
    const shuffled = shuffle(ids, mulberry32(7));
    expect(shuffled).toHaveLength(ids.length);
    expect([...shuffled].sort()).toEqual([...ids].sort());
  });

  it('同 seed 的洗牌結果可重現（測試才能釘住出題）', () => {
    const first = shuffle([1, 2, 3, 4, 5], mulberry32(2026));
    const second = shuffle([1, 2, 3, 4, 5], mulberry32(2026));
    expect(first).toEqual(second);
  });

  it('不改動傳入的陣列', () => {
    const input = [1, 2, 3];
    shuffle(input, mulberry32(1));
    expect(input).toEqual([1, 2, 3]);
  });
});

describe('counts 與主題排序', () => {
  it('用實際單字數覆蓋資料裡的 word_count', () => {
    const topics = [topic('animals', 1), topic('food', 2)];
    const withCounts = topicsWithCounts(topics, WORDS);
    expect(withCounts.map((t) => [t.id, t.word_count])).toEqual([
      ['animals', 3],
      ['food', 1],
    ]);
  });

  it('countByTopic 對每個主題給出正確數字', () => {
    const counts = countByTopic(WORDS);
    expect(counts.get('animals')).toBe(3);
    expect(counts.get('food')).toBe(1);
    expect(counts.get('space')).toBeUndefined();
  });
});

describe('nextIndex', () => {
  it('正常前進 / 後退', () => {
    expect(nextIndex(0, 3, 1)).toBe(1);
    expect(nextIndex(2, 3, 1)).toBe(0); // 到底繞回第一張
    expect(nextIndex(0, 3, -1)).toBe(2); // 往前繞到最後一張
  });

  it('空牌組要爆錯，不要回 -1 讓 UI 拿到 undefined', () => {
    expect(() => nextIndex(0, 0, 1)).toThrow('牌組為空');
  });
});