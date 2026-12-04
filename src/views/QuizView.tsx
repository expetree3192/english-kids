import { useCallback, useEffect, useMemo, useState } from 'react';
import { mulberry32 } from '../core/deck';
import { buildQuizRound, isCorrect, MIN_CHOICES, type Question } from '../core/quiz';
import type { Word } from '../core/types';
import { info } from '../obs/logger';
import { SpeakButton } from '../ui/SpeakButton';
import { WordImage } from '../ui/WordImage';

interface Props {
  /** 題庫（呼叫端負責確保 >= MIN_CHOICES；不足時本元件顯示說明而不是爆掉） */
  pool: readonly Word[];
  /** 干擾項優先取這個主題（不限制答案來源） */
  distractorTopic?: string;
  /** 每次進入測驗換一個 seed，重玩才會出不同題目 */
  seed: number;
  onSpeak: (word: Word, slow: boolean) => void;
  onExit: () => void;
  /** 作答結果寫入學習進度（答對 3 次 → 學會） */
  onRecord: (wordId: string, correct: boolean) => void;
}

const ROUND_SIZE = 6;

/**
 * 聽音選圖：播放單字 → 從 4 張圖選 1。
 *
 * 兒童回饋原則：答錯**不扣分、不變紅**，只把正確答案標出來並唸一次
 * （負向回饋會讓小孩關掉網頁，而我們要的是他願意再玩一輪）。
 */
export function QuizView({ pool, distractorTopic, seed, onSpeak, onExit, onRecord }: Props): React.JSX.Element {
  // 重玩要在「同一個畫面」內換一輪題目；用 location.reload() 會把整個 App 重置回首頁（實測）。
  const [roundSeed, setRoundSeed] = useState(seed);
  const [index, setIndex] = useState(0);
  const [picked, setPicked] = useState<string | null>(null);
  const [correctCount, setCorrectCount] = useState(0);
  const [finished, setFinished] = useState(false);

  // useMemo 必須是純的（React 可能在 StrictMode / 併發渲染下重跑）：
  // 出題可以在這裡算，但 log 這種副作用要放 useEffect，否則一輪會記兩筆。
  const questions = useMemo<Question[] | null>(() => {
    if (pool.length < MIN_CHOICES) return null;
    return buildQuizRound(
      pool,
      ROUND_SIZE,
      mulberry32(roundSeed),
      distractorTopic ? { distractorTopic } : {},
    );
  }, [pool, distractorTopic, roundSeed]);

  useEffect(() => {
    if (!questions) return;
    info('UI', 'QUIZ-START', '開始測驗', {
      questions: questions.length,
      poolSize: pool.length,
      distractorTopic: distractorTopic ?? '(全部)',
      answers: questions.map((q) => q.answer.id),
    });
  }, [questions, pool.length, distractorTopic]);

  const restart = useCallback((): void => {
    setRoundSeed((previous) => (previous === Date.now() ? previous + 1 : Date.now()));
    setIndex(0);
    setPicked(null);
    setCorrectCount(0);
    setFinished(false);
    info('UI', 'QUIZ-RESTART', '再玩一次');
  }, []);

  const speakQuestion = useCallback(
    (question: Question) => {
      onSpeak(question.answer, false);
    },
    [onSpeak],
  );

  if (!questions) {
    return (
      <section className="space-y-4 p-2">
        <p className="text-center text-slate-600">
          這個題庫只有 {pool.length} 個字，至少要 {MIN_CHOICES} 個才能玩聽音選圖。
        </p>
        <SpeakButton variant="ghost" emoji="←" label="回單字列表" onClick={onExit} className="w-full" />
      </section>
    );
  }

  const total = questions.length;

  if (finished) {
    return (
      <section className="flex min-h-[70dvh] flex-col items-center justify-center gap-5 text-center">
        <p className="text-6xl" aria-hidden="true">
          {correctCount === total ? '🏆' : correctCount >= total / 2 ? '🎉' : '💪'}
        </p>
        <h2 className="text-2xl font-extrabold text-slate-800">
          答對 {correctCount} / {total} 題
        </h2>
        <p className="text-slate-500">
          {correctCount === total ? '全部答對！' : '再玩一次會出不同的題目'}
        </p>
        <div className="grid w-full grid-cols-2 gap-3">
          <SpeakButton emoji="🔁" label="再玩一次" onClick={restart} className="text-base" />
          <SpeakButton variant="ghost" emoji="←" label="回列表" onClick={onExit} className="text-base" />
        </div>
      </section>
    );
  }

  const question = questions[index];
  if (!question) {
    // 不該發生：題數與索引由本元件控制。寧可爆也不要靜靜顯示空白。
    throw new Error(`QuizView: index ${index} 超出題數 ${total}`);
  }

  const answered = picked !== null;
  const pickedCorrect = answered && isCorrect(question, picked);

  function choose(choiceId: string): void {
    if (answered) return; // 已作答就不再接受點擊，避免分數重複累加
    setPicked(choiceId);
    const right = isCorrect(question as Question, choiceId);
    if (right) setCorrectCount((value) => value + 1);
    onRecord((question as Question).answer.id, right);
    info('UI', 'QUIZ-ANSWER', right ? '答對' : '答錯', {
      question: index + 1,
      answerId: question?.answer.id,
      pickedId: choiceId,
    });
    // 答對自動再唸一次當獎勵；答錯唸正確答案（兒童版不處罰，只示範正確的）
    onSpeak(question?.answer as Word, false);
  }

  return (
    // 固定一屏高：4 個選項區可壓縮，確保「下一題」一定在視窗內
    // （實測 429px 高的視窗下，min-h 版本會把按鈕推到 y=436 造成點不到）
    <section className="flex h-[calc(100dvh-3rem)] min-h-0 flex-col gap-2">
      <div className="flex items-center justify-between">
        <button
          type="button"
          onClick={onExit}
          className="min-h-11 rounded-xl bg-white px-3 text-sm font-medium text-slate-600 ring-1 ring-amber-200 active:bg-amber-100"
        >
          ← 離開測驗
        </button>
        <span className="font-mono text-sm text-slate-500">
          {index + 1} / {total}　⭐ {correctCount}
        </span>
      </div>

      <div className="grid min-h-0 flex-1 grid-cols-2 grid-rows-2 gap-2">
        {question.choices.map((choice, position) => {
          const isAnswer = choice.id === question.answer.id;
          const wasPicked = choice.id === picked;
          const ring = !answered
            ? 'ring-amber-200'
            : isAnswer
              ? 'ring-4 ring-emerald-400'
              : wasPicked
                ? 'ring-4 ring-rose-300'
                : 'ring-amber-200 opacity-50';

          return (
            <button
              key={choice.id}
              type="button"
              onClick={() => choose(choice.id)}
              disabled={answered}
              // 供自動化測試精準點到「正確答案」；不影響使用者（畫面上不顯示）
              data-word-id={choice.id}
              // 讀屏不能唸出單字（那就直接給答案了），所以用序號
              aria-label={`選項 ${position + 1}`}
              className={`flex min-h-0 flex-col items-center justify-center gap-1 overflow-hidden rounded-3xl bg-white p-2 shadow-sm ring-1 ${ring} active:bg-amber-50`}
            >
              {/*
                圖片用 fit="fill" 撐滿格子剩下的空間：選項格高度由 flex 決定，
                用固定字級會變成「小圖放在大空盒」——實測 390×844 下圖只佔格子 3.6% 面積。
              */}
              <span className="relative flex min-h-0 w-full flex-1 items-center justify-center">
                <WordImage image={choice.image} alt="選項圖片" fit="fill" />
                {/*
                  正確答案只在角落給 ✓ 徽章（absolute，不佔版面）。
                  先前把「單字＋音標」塞進格子裡，長片語會把那一格的圖壓小、
                  四格圖片尺寸不一致（實測 180 vs 218 px）——文字改放回饋列，
                  格子就永遠同尺寸；✓ 也讓狀態不只靠顏色（色弱可辨）。
                */}
                {answered && isAnswer ? (
                  <span
                    aria-hidden="true"
                    className="absolute right-1.5 top-1.5 flex h-7 w-7 items-center justify-center rounded-full bg-emerald-500 text-base font-bold text-white shadow"
                  >
                    ✓
                  </span>
                ) : null}
              </span>
              {/*
                文字列「永遠」預留高度（未作答時是空的）：否則答對那格會因為多出
                單字＋音標把圖片壓小，四格圖片尺寸不一致、作答瞬間版面還會跳
                （實測 390×640 下 159px → 122px）。
              */}

            </button>
          );
        })}
      </div>

      {/*
        回饋區保留 88px（min-h-[5.5rem]）：實測最長的答案（May I go to the toilet? 的
        單字＋音標＋中文折成 2 行）需要 85px；留 88px 可以讓 296 個字全部都不推擠版面。
        用 min-h 而不是 h，未來出現更長的內容會自己長高，不會被切掉。
      */}
      <div className="flex min-h-[5.5rem] shrink-0 flex-col justify-center">
        {answered ? (
          <div className="space-y-1">
            <p className={`text-center text-lg font-bold ${pickedCorrect ? 'text-emerald-600' : 'text-slate-700'}`}>
              {pickedCorrect ? '✓ 答對了！' : '正確答案是：'}
            </p>
            {/* 單字＋音標＋中文都在這裡顯示：空間是整列寬，長片語不會擠爆格子 */}
            <p className="flex flex-wrap items-baseline justify-center gap-x-2 text-center">
              <span className="text-xl font-extrabold text-slate-800">{question.answer.word}</span>
              {question.answer.ipa ? (
                <span className="font-mono text-base text-slate-600">{question.answer.ipa}</span>
              ) : null}
              <span className="text-base text-slate-500">{question.answer.zh}</span>
            </p>
          </div>
        ) : (
          <p className="text-center text-sm text-slate-400">先按「聽一次」，再選出你聽到的圖片</p>
        )}
      </div>

      {/*
        「聽一次」與「下一題」同一列、放在圖片下方。
        未作答時「下一題」用 invisible（不是不渲染）：保留寬度 → 作答時按鈕不會位移，
        也避免小孩看到一顆不能按的灰按鈕。
      */}
      <div className="grid shrink-0 grid-cols-2 gap-2">
        <SpeakButton
          emoji="🔊"
          label="聽一次"
          onClick={() => speakQuestion(question)}
          className="w-full"
          ariaLabel="再聽一次題目"
        />
        <button
          type="button"
          onClick={() => {
            if (index + 1 >= total) {
              setFinished(true);
              info('UI', 'QUIZ-FINISH', '測驗結束', { correct: correctCount, total });
            } else {
              setIndex(index + 1);
              setPicked(null);
            }
          }}
          disabled={!answered}
          aria-hidden={!answered}
          className={`min-h-14 w-full rounded-2xl bg-amber-500 px-6 text-lg font-bold text-white active:bg-amber-600 ${
            answered ? '' : 'invisible'
          }`}
        >
          {index + 1 >= total ? '看結果' : '下一題'}
        </button>
      </div>
    </section>
  );
}