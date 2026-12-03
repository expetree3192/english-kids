/**
 * 內容型別（與 public/data/*.json 一一對應）。
 *
 * 契約變更時這份檔案要同步改，並且 data/schema.json 的 schemaVersion 要 +1
 * —— build_data.py 會擋版本不符，避免前後端各跑一套。
 */

export type Pos = 'noun' | 'verb' | 'adj' | 'adv' | 'pron' | 'prep' | 'num' | 'phrase';

/**
 * 圖片是 discriminated union：唯一懂「兩種來源」的地方是 <WordImage>。
 * 未來要換成實拍圖或 AI 插圖，只改 CSV 的 image_type，不動任何元件。
 */
export type WordImage =
  | { type: 'emoji'; value: string }
  | { type: 'file'; src: string; alt: string };

export interface Example {
  en: string;
  zh: string;
}

/** 路徑一律相對（不帶開頭 /），由 services 層拼 BASE_URL —— 見 PLAN §2.3 */
export interface AudioPaths {
  normal: string;
  slow: string;
}

export interface Word {
  id: string;
  word: string;
  pos: Pos;
  zh: string;
  topic: string;
  level: number;
  image: WordImage;
  example: Example | null;
  ipa: string | null;
  audio: AudioPaths;
}

export interface Topic {
  id: string;
  name_en: string;
  name_zh: string;
  emoji: string;
  order: number;
  word_count: number;
}

export interface Manifest {
  schema_version: number;
  content_hash: string;
  counts: { topics: number; words: number };
  audio: { expected: number; present: number; missing: string[] };
  images: { emoji: number; file: number };
}

export interface Content {
  schemaVersion: number;
  contentHash: string;
  topics: Topic[];
  words: Word[];
  manifest: Manifest;
}

export const SUPPORTED_SCHEMA_VERSION = 1;