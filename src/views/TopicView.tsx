import type { Topic, Word } from '../core/types';
import { SpeakButton } from '../ui/SpeakButton';
import { WordCard } from '../ui/WordCard';

interface Props {
  topic: Topic | undefined;
  words: readonly Word[];
  onSpeak: (word: Word, slow: boolean) => void;
  onExit: () => void;
  onEnterCards: () => void;
  onStartQuiz: () => void;
  /** 題庫是否湊得出 4 個選項（不足時按鈕顯示為準備中） */
  canQuiz: boolean;
  /** 已學會的單字 id */
  learnedIds: ReadonlySet<string>;
}

export function TopicView({
  topic,
  words,
  onSpeak,
  onExit,
  onEnterCards,
  onStartQuiz,
  canQuiz,
  learnedIds,
}: Props): React.JSX.Element {
  if (!topic) {
    return (
      <section className="p-6 text-center text-slate-500">
        找不到這個主題。
        <button type="button" onClick={onExit} className="ml-2 underline">
          回首頁
        </button>
      </section>
    );
  }

  return (
    <section className="space-y-4">
      <div className="flex items-center justify-between">
        <button type="button" onClick={onExit} className="min-h-11 rounded-xl px-2 text-sm text-slate-500 active:bg-amber-100">
          ← 回主題
        </button>
        <span className="text-sm text-slate-400">{words.length} 個字</span>
      </div>

      <header className="flex items-center gap-3">
        <span aria-hidden="true" className="text-4xl">
          {topic.emoji}
        </span>
        <div>
          <h2 className="text-2xl font-extrabold text-slate-800">{topic.name_zh}</h2>
          <p className="text-xs text-slate-400">{topic.name_en}</p>
        </div>
      </header>

      <div className="grid grid-cols-2 gap-3">
        <SpeakButton
          emoji="🃏"
          label="卡片模式"
          onClick={onEnterCards}
          className="w-full text-base"
          ariaLabel="進入卡片模式"
        />
        <SpeakButton
          variant="ghost"
          emoji="🎧"
          label={canQuiz ? '聽力測驗' : '測驗準備中'}
          onClick={onStartQuiz}
          className="w-full text-base"
          ariaLabel="進入聽力測驗"
        />
      </div>

      <div className="space-y-3">
        {words.map((word) => (
          <WordCard key={word.id} word={word} onSpeak={onSpeak} learned={learnedIds.has(word.id)} />
        ))}
      </div>

      {words.length === 0 ? <p className="text-center text-slate-400">這個主題還沒有單字。</p> : null}
    </section>
  );
}