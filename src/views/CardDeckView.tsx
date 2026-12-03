import { useEffect } from 'react';
import type { Word } from '../core/types';
import { SpeakButton } from '../ui/SpeakButton';
import { WordImage } from '../ui/WordImage';
import { WordNote } from '../ui/WordNote';

interface Props {
  words: readonly Word[];
  index: number;
  onNavigate: (nextIndex: number) => void;
  onSpeak: (word: Word, slow: boolean) => void;
  onExit: () => void;
}

/** 一次一張的大字卡，適合親子共讀。左右鍵與滑動都可換卡。 */
export function CardDeckView({ words, index, onNavigate, onSpeak, onExit }: Props): React.JSX.Element {
  const word = words[index];

  // 鍵盤 ←/→ 切卡（PC 使用者不想一直用滑鼠；也讓自動化測試好操作）
  useEffect(() => {
    function onKeyDown(event: KeyboardEvent): void {
      if (event.key === 'ArrowLeft') onNavigate(index - 1);
      if (event.key === 'ArrowRight') onNavigate(index + 1);
    }
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [index, onNavigate]);
  if (!word) {
    return (
      <section className="p-6 text-center text-slate-500">
        這個主題還沒有單字。
        <button type="button" onClick={onExit} className="ml-2 underline">
          回上一頁
        </button>
      </section>
    );
  }

  return (
    // 卡片模式要「一屏看完」：用 dvh 撐滿，卡片吃掉剩餘高度，
    // 控制列在最下方（實測原本的固定高度會讓按鈕落到視窗外，小孩看不到）。
    <section className="flex h-[calc(100dvh-3rem)] min-h-0 flex-col gap-2">
      <div className="flex items-center justify-between">
        <button
          type="button"
          onClick={onExit}
          className="min-h-11 rounded-xl bg-white px-3 text-sm font-medium text-slate-600 ring-1 ring-amber-200 active:bg-amber-100"
        >
          ← 回列表
        </button>
        <span className="font-mono text-sm text-slate-500">
          {index + 1} / {words.length}
        </span>
      </div>

      <div
        className="flex min-h-0 flex-1 flex-col items-center justify-center gap-2 overflow-hidden rounded-3xl bg-white p-4 shadow-sm ring-1 ring-amber-200"
        role="group"
        aria-label={`單字卡 ${word.word}`}
      >
        <button
          type="button"
          onClick={() => onSpeak(word, false)}
          aria-label={`播放 ${word.word} 的發音`}
          className="flex flex-col items-center gap-2 rounded-2xl p-2 active:bg-amber-50"
        >
          <WordImage image={word.image} alt={word.word} className="text-7xl sm:text-8xl" />
          <span className="text-4xl font-extrabold tracking-tight text-slate-800 sm:text-5xl">
            {word.word}
          </span>
        </button>
        <p className="text-xl text-slate-600 sm:text-2xl">{word.zh}</p>
        {/* 音標放大到 text-lg：原本 text-xs 在手機上幾乎看不見（片語音標還會換行） */}
        {word.ipa ? (
          <p className="break-words px-2 text-center font-mono text-lg leading-snug text-slate-600">
            {word.ipa}
          </p>
        ) : null}
        {word.example ? (
          // 矮視窗（<640px 高）隱藏例句：卡片模式的目標是「字 + 圖」，
          // 例句在列表頁看得到，不需要擠掉下方按鈕。
          <p className="mt-1 hidden text-center text-base leading-snug text-slate-700 [@media(min-height:640px)]:block">
            {word.example.en}
            <span className="block text-sm text-slate-500">{word.example.zh}</span>
          </p>
        ) : null}
      </div>

      {/* 收合的註記只佔一行，展開時吃掉的是 group 的彈性高度，不會把控制列推出去 */}
      <WordNote note={word.note} align="center" />

      <div className="grid grid-cols-4 gap-2">
        <SpeakButton
          variant="ghost"
          emoji="◀"
          label="上一張"
          onClick={() => onNavigate(index - 1)}
          className="flex-col gap-0 px-1 text-sm"
        />
        <SpeakButton
          emoji="🔊"
          label="唸一次"
          onClick={() => onSpeak(word, false)}
          className="flex-col gap-0 px-1 text-sm"
        />
        <SpeakButton
          variant="ghost"
          emoji="▶"
          label="下一張"
          onClick={() => onNavigate(index + 1)}
          className="flex-col gap-0 px-1 text-sm"
        />
        <SpeakButton
          variant="ghost"
          emoji="🐢"
          label="慢速"
          onClick={() => onSpeak(word, true)}
          className="flex-col gap-0 px-1 text-sm"
          ariaLabel={`慢速播放 ${word.word}`}
        />
      </div>
    </section>
  );
}