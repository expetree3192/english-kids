/**
 * 發音播放器（唯一碰 <audio> / speechSynthesis 的地方）。
 *
 * 兩個 provider：
 * 1. filePlayer（主）：播放預生成的 MP3。發音一致、離線可用、延遲約 50ms。
 * 2. speechFallback：manifest 說某個字沒有音檔、或播放失敗時，退回瀏覽器語音。
 *
 * 已知限制：手機（iOS Safari）要求播放必須在使用者手勢中觸發。
 * 因此所有 speak() 都由 click 呼叫，並且 unlock() 會在第一次觸碰時先播一段靜音，
 * 讓同一個 element 在後續（例如自動唸下一張卡）也能發聲。
 */
import type { Word } from '../core/types';
import { debug, error, info, warn } from '../obs/logger';
import { assetUrl } from './dataSource';

export interface SpeakOptions {
  slow?: boolean;
}

export interface AudioPlayer {
  /** 必須在使用者手勢中呼叫一次（iOS/Android 的自動播放限制）。 */
  unlock: () => void;
  speak: (word: Word, options?: SpeakOptions) => Promise<void>;
  stop: () => void;
  dispose: () => void;
}

/** 4 秒的 8kHz 靜音 WAV，只用來解鎖 autoplay 政策。 */
const SILENT_WAV =
  'data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAgD4AAAB9AAACABAAZGF0YQAAAAA=';

export function createAudioPlayer(missingFiles: ReadonlySet<string>): AudioPlayer {
  let element: HTMLAudioElement | null = null;
  let unlocked = false;
  let currentId: string | null = null;

  function ensureElement(): HTMLAudioElement {
    if (element) return element;
    const audio = new Audio();
    audio.preload = 'auto';
    audio.addEventListener('ended', () => {
      debug('Audio', 'ENDED', '播放結束', { id: currentId });
    });
    audio.addEventListener('play', () => {
      debug('Audio', 'EVENT-PLAY', 'element 開始播放', { id: currentId });
    });
    element = audio;
    return audio;
  }

  function hasFile(word: Word, slow: boolean): boolean {
    const key = slow ? `${word.id}.slow.mp3` : `${word.id}.mp3`;
    return !missingFiles.has(key);
  }

  function speakWithBrowser(word: Word, reason: string): void {
    if (typeof window.speechSynthesis === 'undefined') {
      error('Audio', 'NO-FALLBACK', '瀏覽器不支援 speechSynthesis，這個字不會有聲音', { id: word.id });
      return;
    }
    warn('Audio', 'FALLBACK', '改用瀏覽器語音', { id: word.id, reason });
    const utterance = new SpeechSynthesisUtterance(word.word);
    utterance.lang = 'en-US';
    utterance.rate = 0.85;
    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(utterance);
  }

  return {
    unlock(): void {
      if (unlocked) return;
      unlocked = true;
      // 用**獨立**的 element 解鎖：若沿用播放用的 element，下面的 pause()
      // 會和緊接著的 speak() 搶同一個 src，把剛開始的單字切掉（實測會沒聲音）。
      const primer = new Audio(SILENT_WAV);
      void primer
        .play()
        .then(() => {
          primer.pause();
          info('Audio', 'UNLOCK', 'autoplay 已解鎖');
        })
        .catch((err: unknown) => {
          // 不是致命錯誤：真正的播放仍在 click 裡發生，只是自動續播可能受限
          warn('Audio', 'UNLOCK', '解鎖失敗（仍可在點擊時播放）', {
            reason: err instanceof Error ? err.message : String(err),
          });
        });
    },

    async speak(word: Word, options: SpeakOptions = {}): Promise<void> {
      const slow = options.slow === true;
      this.stop();

      if (!hasFile(word, slow)) {
        speakWithBrowser(word, 'manifest 標記缺檔');
        return;
      }

      const relative = slow ? word.audio.slow : word.audio.normal;
      const url = assetUrl(relative);
      const audio = ensureElement();
      currentId = slow ? `${word.id}.slow` : word.id;

      // 不要再設 currentTime = 0：指定 src 本身就會重置，
      // 額外的 seek 會讓 pending 的 play() 被中斷（實測回 AbortError）。
      audio.src = url;
      debug('Audio', 'PLAY', '播放', { id: word.id, slow, url });

      try {
        await audio.play();
        info('Audio', 'PLAY-OK', '發音中', { id: currentId });
      } catch (err) {
        const name = err instanceof Error ? err.name : String(err);

        // AbortError ＝ 這次載入被中斷（例如使用者連續點兩張卡），不是壞檔。
        // 只要元素其實在播，就當成功 —— 否則會同時播瀏覽器語音＋MP3，小孩聽到兩個聲音。
        if (name === 'AbortError' && !audio.paused) {
          info('Audio', 'PLAY-OK', '播放中（前一次請求被中斷，屬正常換檔）', { id: currentId });
          return;
        }
        if (name === 'AbortError') {
          debug('Audio', 'ABORTED', '播放被中斷且未在播放，忽略', { id: currentId });
          return;
        }

        error('Audio', 'PLAY-FAIL', '播放失敗', { id: currentId, reason: name });
        speakWithBrowser(word, `播放失敗 ${name}`);
      }
    },

    stop(): void {
      if (!element) return;
      element.pause();
      element.currentTime = 0;
      currentId = null;
    },

    dispose(): void {
      if (element) {
        element.pause();
        element.src = '';
        element = null;
      }
      if (typeof window.speechSynthesis !== 'undefined') window.speechSynthesis.cancel();
    },
  };
}

/** 由 manifest 的 missing 清單建索引（含慢速檔名）。 */
export function missingAudioSet(missing: readonly string[]): Set<string> {
  return new Set(missing);
}