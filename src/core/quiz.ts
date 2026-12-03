/**
 * 出題邏輯（純函數）：不 import React、不碰 DOM、不看時間。
 *
 * 設計約束：
 * 1. **同 seed 同題目**：出題用外部傳入的 rng（見 core/deck 的 mulberry32），
 *    測試才能釘住「干擾項不得等於答案」這類不變式。
 * 2. **湊不出四個選項就爆錯**，不要回一個殘缺的題目讓 UI 自己補。
 *    兒童題目少於選項數會直接壞掉（重複的圖卡讓小孩困惑）。
 * 3. **干擾項優先同主題**：同主題的字在語意上更接近，比跨主題亂湊更有鑑別度。
 */
import type { Word } from './types';

export const MIN_CHOICES = 4;
export const DEFAULT_ROUND_SIZE = 6;

export interface Question {
  kind: 'listen-pick-image';
  answer: Word;
  /** 恆為 MIN_CHOICES 個、id 不重複、必定包含 answer */
  choices: Word[];
}

export interface MakeQuestionOptions {
  /**
   * **只影響干擾項**，不限制答案來源：題庫跨主題時，干擾項優先挑同類字。
   * 答案要不要限定主題由呼叫端決定（呼叫端把 pool 過濾成該主題的字即可）。
   */
  distractorTopic?: string;
}

function dedupeById(pool: readonly Word[]): Word[] {
  const seen = new Set<string>();
  const unique: Word[] = [];
  for (const word of pool) {
    if (seen.has(word.id)) continue;
    seen.add(word.id);
    unique.push(word);
  }
  return unique;
}

function pick<T>(items: readonly T[], rng: () => number, what: string): T {
  if (items.length === 0) throw new Error(`quiz: 無法從空的${what}取樣`);
  const index = Math.floor(rng() * items.length);
  const item = items[index];
  if (item === undefined) throw new Error(`quiz: ${what}索引越界 index=${index} len=${items.length}`);
  return item;
}

function shuffleInPlace<T>(items: T[], rng: () => number): T[] {
  for (let i = items.length - 1; i > 0; i -= 1) {
    const j = Math.floor(rng() * (i + 1));
    const a = items[i];
    const b = items[j];
    if (a === undefined || b === undefined) throw new Error('quiz: 洗牌索引越界');
    items[i] = b;
    items[j] = a;
  }
  return items;
}

function assertPoolSize(unique: readonly Word[]): void {
  if (unique.length < MIN_CHOICES) {
    throw new Error(
      `quiz: 題庫至少需要 ${MIN_CHOICES} 個不同的字（目前 ${unique.length} 個），否則湊不出 ${MIN_CHOICES} 個選項`,
    );
  }
}

/** 為指定的答案組一題。抽離出來讓一輪測驗不會重複出同一個字。 */
function buildQuestionFor(
  unique: readonly Word[],
  answer: Word,
  rng: () => number,
  options: MakeQuestionOptions,
): Question {
  const others = unique.filter((word) => word.id !== answer.id);
  const sameTopic = options.distractorTopic
    ? others.filter((word) => word.topic === options.distractorTopic)
    : [];

  const needed = MIN_CHOICES - 1;
  const distractors: Word[] = [];

  if (sameTopic.length >= needed) {
    distractors.push(...shuffleInPlace([...sameTopic], rng).slice(0, needed));
  } else {
    distractors.push(...shuffleInPlace([...sameTopic], rng));
    const chosen = new Set(distractors.map((word) => word.id));
    const rest = shuffleInPlace(
      others.filter((word) => !chosen.has(word.id)),
      rng,
    );
    distractors.push(...rest.slice(0, needed - distractors.length));
  }

  if (distractors.length !== needed) {
    // 理論上不會發生（unique >= MIN_CHOICES 保證 others >= 3），但寧可爆也不要給殘缺題
    throw new Error(`quiz: 干擾項不足 ${needed} 個（實得 ${distractors.length}）`);
  }

  return {
    kind: 'listen-pick-image',
    answer,
    choices: shuffleInPlace([answer, ...distractors], rng),
  };
}

/** 出一題（答案隨機）。 */
export function makeQuestion(
  pool: readonly Word[],
  rng: () => number,
  options: MakeQuestionOptions = {},
): Question {
  const unique = dedupeById(pool);
  assertPoolSize(unique);
  return buildQuestionFor(unique, pick(unique, rng, '題庫'), rng, options);
}

/** 出一輪不重複答案的題目（同一輪不會問同一個字兩次）。 */
export function buildQuizRound(
  pool: readonly Word[],
  count: number = DEFAULT_ROUND_SIZE,
  rng: () => number,
  options: MakeQuestionOptions = {},
): Question[] {
  const unique = dedupeById(pool);
  assertPoolSize(unique);
  if (!Number.isInteger(count) || count <= 0) {
    throw new Error(`quiz: 題數必須是正整數（收到 ${count}）`);
  }
  const answers = shuffleInPlace([...unique], rng).slice(0, Math.min(count, unique.length));
  return answers.map((answer) => buildQuestionFor(unique, answer, rng, options));
}

/** 答對與否（純比較，UI 不用自己寫）。 */
export function isCorrect(question: Question, choiceId: string): boolean {
  return question.answer.id === choiceId;
}