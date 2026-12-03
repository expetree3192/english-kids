import type { Word } from '../core/types';
import { SpeakButton } from './SpeakButton';
import { WordImage } from './WordImage';
import { WordNote } from './WordNote';

interface Props {
  word: Word;
  onSpeak: (word: Word, slow: boolean) => void;
  /** 答對 3 次以上（進度存 localStorage） */
  learned?: boolean;
}

/**
 * 單字卡：整張卡（圖 + 英文）就是發音按鈕 —— 小孩會直覺地去摸圖片。
 * 慢速是獨立按鈕，避免「點兩下」這種需要教學的互動。
 */
export function WordCard({ word, onSpeak, learned = false }: Props): React.JSX.Element {
  return (
    <article
      className={`rounded-3xl bg-white p-4 shadow-sm ring-1 ${
        learned ? 'ring-2 ring-emerald-300' : 'ring-amber-200'
      }`}
    >
      <button
        type="button"
        onClick={() => onSpeak(word, false)}
        aria-label={`播放 ${word.word} 的發音`}
        className="flex w-full items-center gap-4 rounded-2xl p-2 text-left active:bg-amber-50"
      >
        <WordImage image={word.image} alt={word.word} className="text-6xl" />
        <span className="min-w-0 flex-1">
          <span className="block truncate text-3xl font-extrabold tracking-tight text-slate-800">
            {word.word}
          </span>
          <span className="block text-xl text-slate-600">{word.zh}</span>
          {/*
            音標與說明放大：原本 text-xs / text-slate-400 對小孩和家長都太小吃力。
            break-words 是必要的 —— 片語音標（/meɪ aɪ ɡoʊ tuː ðə ˈtɔɪlət/）比單字長一倍。
          */}
          {word.ipa ? (
            <span className="mt-0.5 block break-words font-mono text-lg leading-snug text-slate-600">
              {word.ipa}
            </span>
          ) : null}
        </span>
        <span aria-hidden="true" className="text-3xl">
          {learned ? '⭐' : '🔊'}
        </span>
      </button>

      {word.example ? (
        <p className="mt-2 border-t border-amber-100 pt-2 text-lg leading-snug text-slate-700">
          {word.example.en}
          <span className="ml-2 text-base text-slate-500">{word.example.zh}</span>
        </p>
      ) : null}

      <div className="mt-2 border-t border-amber-50 pt-1">
        <WordNote note={word.note} />
      </div>

      <div className="mt-3 flex justify-end">
        <SpeakButton
          variant="ghost"
          emoji="🐢"
          label="慢速"
          onClick={() => onSpeak(word, true)}
          className="min-h-12 px-4 text-base"
          ariaLabel={`慢速播放 ${word.word}`}
        />
      </div>
    </article>
  );
}