/**
 * 資料載入（唯一的 fetch 出口）。
 *
 * 鐵律（PLAN §2.3）：
 * 1. 所有資產 URL 都用 `import.meta.env.BASE_URL` 拼接 —— GitHub Pages 掛在
 *    /english-kids/ 子路徑，任何以 / 開頭的路徑都會 404；本地 dev 也用同一 base，
 *    所以這段程式碼在兩邊走完全一樣的路。
 * 2. 形狀驗證 fail-fast：JSON 缺欄位不要讓它流進 UI 變成 undefined 渲染。
 */
import type { Content, Manifest, Topic, Word } from '../core/types';
import { SUPPORTED_SCHEMA_VERSION } from '../core/types';
import { debug, error, info, warn } from '../obs/logger';

export class DataLoadError extends Error {
  readonly detail: string;
  constructor(detail: string) {
    super('內容載入失敗');
    this.name = 'DataLoadError';
    this.detail = detail;
  }
}

const BASE_URL = import.meta.env.BASE_URL;

/** 相對路徑 → 可用的 URL。空字串代表直接回 BASE_URL。 */
export function assetUrl(relativePath: string): string {
  if (relativePath.startsWith('/')) {
    // 這種路徑在 Pages 子路徑下必定 404；提早爆掉而不是讓 UI 靜靜地沒聲音
    throw new Error(`資產路徑不得以 '/' 開頭：${relativePath}`);
  }
  return `${BASE_URL}${relativePath}`;
}

async function fetchJson<T>(relativePath: string, signal?: AbortSignal): Promise<T> {
  const url = assetUrl(relativePath);
  debug('Data', 'FETCH', 'request', { url });
  const response = await fetch(url, { cache: 'no-cache', signal });
  if (!response.ok) {
    throw new DataLoadError(`${relativePath} → HTTP ${response.status}`);
  }
  return (await response.json()) as T;
}

function assertWordShape(word: unknown, index: number): asserts word is Word {
  const candidate = word as Partial<Word> | null;
  const where = `words[${index}]`;
  if (!candidate || typeof candidate.id !== 'string' || candidate.id === '') {
    throw new DataLoadError(`${where} 缺少 id`);
  }
  if (typeof candidate.word !== 'string' || candidate.word === '') {
    throw new DataLoadError(`${where} (${candidate.id}) 缺少 word`);
  }
  if (!candidate.image || (candidate.image.type !== 'emoji' && candidate.image.type !== 'file')) {
    throw new DataLoadError(`${where} (${candidate.id}) image.type 不合法`);
  }
  if (!candidate.audio || typeof candidate.audio.normal !== 'string') {
    throw new DataLoadError(`${where} (${candidate.id}) 缺少 audio.normal`);
  }
  if (typeof candidate.topic !== 'string') {
    throw new DataLoadError(`${where} (${candidate.id}) 缺少 topic`);
  }
}

function assertTopicShape(topic: unknown, index: number): asserts topic is Topic {
  const candidate = topic as Partial<Topic> | null;
  const where = `topics[${index}]`;
  if (!candidate || typeof candidate.id !== 'string' || candidate.id === '') {
    throw new DataLoadError(`${where} 缺少 id`);
  }
  if (typeof candidate.name_zh !== 'string' || typeof candidate.emoji !== 'string') {
    throw new DataLoadError(`${where} (${candidate.id}) 缺少 name_zh / emoji`);
  }
  if (!candidate.image || (candidate.image.type !== 'emoji' && candidate.image.type !== 'file')) {
    throw new DataLoadError(`${where} (${candidate.id}) image.type 不合法`);
  }
}

/** 載入三份 JSON 並組成單一 Content（前端只認這一個物件）。 */
export async function loadContent(signal?: AbortSignal): Promise<Content> {
  const started = performance.now();
  info('Data', 'LOAD', '開始載入內容');

  const [topicsPayload, wordsPayload, manifest] = await Promise.all([
    fetchJson<{ schema_version: number; topics: Topic[] }>('data/topics.json', signal),
    fetchJson<{ schema_version: number; words: Word[] }>('data/words.json', signal),
    fetchJson<Manifest>('data/manifest.json', signal),
  ]);

  if (topicsPayload.schema_version !== SUPPORTED_SCHEMA_VERSION) {
    throw new DataLoadError(
      `topics.json schema_version=${topicsPayload.schema_version}，前端支援 ${SUPPORTED_SCHEMA_VERSION}`,
    );
  }
  if (wordsPayload.schema_version !== SUPPORTED_SCHEMA_VERSION) {
    throw new DataLoadError(
      `words.json schema_version=${wordsPayload.schema_version}，前端支援 ${SUPPORTED_SCHEMA_VERSION}`,
    );
  }

  const topics = topicsPayload.topics ?? [];
  const words = wordsPayload.words ?? [];
  if (topics.length === 0) throw new DataLoadError('topics.json 沒有任何主題');
  if (words.length === 0) throw new DataLoadError('words.json 沒有任何單字');

  topics.forEach(assertTopicShape);
  words.forEach(assertWordShape);

  const knownTopics = new Set(topics.map((t) => t.id));
  const orphans = words.filter((w) => !knownTopics.has(w.topic)).map((w) => w.id);
  if (orphans.length > 0) {
    throw new DataLoadError(`單字指向不存在的主題：${orphans.join(', ')}`);
  }

  const missingAudio = manifest.audio.expected - manifest.audio.present;
  if (missingAudio > 0) {
    warn('Data', 'AUDIO-MISSING', '部分單字沒有音檔，將降級為瀏覽器語音', { missing: missingAudio });
  }

  const content: Content = {
    schemaVersion: topicsPayload.schema_version,
    contentHash: manifest.content_hash,
    topics: [...topics].sort((a, b) => a.order - b.order),
    words,
    manifest,
  };

  info('Data', 'LOAD', '內容載入完成', {
    topics: content.topics.length,
    words: content.words.length,
    audioPresent: manifest.audio.present,
    audioExpected: manifest.audio.expected,
    ms: Math.round(performance.now() - started),
  });
  debug('Data', 'HASH', 'content_hash', { hash: content.contentHash });
  return content;
}

/** 方便除錯：載入失敗時把細節同時寫進 log（UI 只顯示簡短訊息）。 */
export function logLoadFailure(err: unknown): string {
  const detail = err instanceof DataLoadError ? err.detail : err instanceof Error ? err.message : String(err);
  error('Data', 'LOAD-FAIL', '內容載入失敗', { detail });
  return detail;
}