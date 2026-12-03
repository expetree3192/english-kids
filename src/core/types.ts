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
  /** 家長參考用：義項來源、取第幾種讀音、圖片來源；沒有就是 null */
  note: string | null;
  audio: AudioPaths;
}

export interface Topic {
  id: string;
  name_en: string;
  name_zh: string;
  /** 舊的 emoji，保留下來當 image 的 fallback 與資料稽核用 */
  emoji: string;
  /** 主題卡圖；與 Word.image 共用同一種 discriminated union */
  image: WordImage;
  order: number;
  word_count: number;
}

export interface Manifest {
  schema_version: number;
  content_hash: string;
  counts: { topics: number; words: number };
  audio: { expected: number; present: number; missing: string[] };
  /** 單字圖（emoji / file）與主題圖（topic）分開計數 */
  images: { emoji: number; file: number; topic: number };
}

export interface Content {
  schemaVersion: number;
  contentHash: string;
  topics: Topic[];
  words: Word[];
  manifest: Manifest;
}

/** v2：Topic 多了 image、Word 多了 note（build_data 會擋版本不符） */
export const SUPPORTED_SCHEMA_VERSION = 2;