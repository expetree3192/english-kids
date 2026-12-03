import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { buildDeck, nextIndex, topicsWithCounts } from './core/deck';
import type { Content, Word } from './core/types';
import { info, warn } from './obs/logger';
import type { AudioPlayer } from './services/audio';
import { createAudioPlayer, missingAudioSet } from './services/audio';
import { loadContent, logLoadFailure } from './services/dataSource';
import { createProgressStore } from './core/progress';
import { MIN_CHOICES } from './core/quiz';
import { CardDeckView } from './views/CardDeckView';
import { HomeView } from './views/HomeView';
import { QuizView } from './views/QuizView';
import { TopicView } from './views/TopicView';

type View =
  | { name: 'home' }
  | { name: 'topic'; topicId: string }
  | { name: 'cards'; topicId: string; index: number }
  | { name: 'quiz'; topicId: string; seed: number };

/**
 * 畫面只有三個（home / topic / cards），用 state 當路由。
 * 刻意不引入 react-router：GitHub Pages 對 SPA 的 404 fallback 不友善，
 * 而 MVP 也不需要 URL 分享（PLAN §2.3）。
 */
export default function App(): React.JSX.Element {
  const [content, setContent] = useState<Content | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [view, setView] = useState<View>({ name: 'home' });
  const playerRef = useRef<AudioPlayer | null>(null);

  // lazy init：createProgressStore 只跑一次（不是每次 render 都讀 localStorage）
  const [progress] = useState(() => createProgressStore(window.localStorage));
  const [progressVersion, setProgressVersion] = useState(0);

  useEffect(() => {
    const unsubscribe = progress.subscribe(() => setProgressVersion((value) => value + 1));
    return unsubscribe;
  }, [progress]);

  const learnedIds = useMemo(() => {
    // progressVersion 是「換一輪」的觸發器：store 是 mutable 的，React 需要一個新值才知道要重算
    void progressVersion;
    return progress.learnedIds();
  }, [progress, progressVersion]);

  useEffect(() => {
    const controller = new AbortController();
    info('UI', 'MOUNT', 'App mounted');

    loadContent(controller.signal)
      .then((loaded) => {
        setContent(loaded);
        playerRef.current = createAudioPlayer(missingAudioSet(loaded.manifest.audio.missing));
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        setLoadError(logLoadFailure(err));
      });

    return () => {
      controller.abort();
      playerRef.current?.dispose();
      playerRef.current = null;
      info('UI', 'UNMOUNT', 'App unmounted');
    };
  }, []);

  useEffect(() => {
    info('UI', 'NAV', 'view changed', {
      view: view.name,
      ...('topicId' in view ? { topicId: view.topicId } : {}),
    });
  }, [view]);

  const speak = useCallback((word: Word, slow: boolean): void => {
    const player = playerRef.current;
    if (!player) {
      warn('Audio', 'NOT-READY', '播放器尚未初始化，忽略這次點擊', { id: word.id });
      return;
    }
    // 必須在 click 的同步呼叫堆疊裡 unlock（iOS/Android 的自動播放限制）
    player.unlock();
    void player.speak(word, { slow });
  }, []);

  const topics = useMemo(
    () => (content ? topicsWithCounts(content.topics, content.words) : []),
    [content],
  );

  const activeTopicId = view.name === 'home' ? null : view.topicId;
  const deck = useMemo(
    () => (content && activeTopicId ? buildDeck(content.words, activeTopicId) : []),
    [content, activeTopicId],
  );

  // 題庫要湊得出 4 個選項。主題字太少時退回全部單字（實測：目前每個主題只有 1–2 個字），
  // 並留一行 WARN 說明 —— 不要讓使用者以為「測驗壞了」。
  const quizPool = deck.length >= MIN_CHOICES ? deck : (content?.words ?? []);
  const distractorTopic = deck.length >= MIN_CHOICES ? activeTopicId ?? undefined : undefined;

  if (loadError) {
    return (
      <main className="mx-auto max-w-xl p-6">
        <h1 className="text-xl font-bold text-red-600">內容載入失敗</h1>
        <p className="mt-2 break-all text-sm text-slate-600">{loadError}</p>
        <p className="mt-4 text-xs text-slate-400">
          請確認 public/data/*.json 存在（執行 <code>npm run data</code>），並查看 Console 的{' '}
          <code>[Data][LOAD-FAIL]</code> 記錄。
        </p>
      </main>
    );
  }

  if (!content) {
    return (
      <main className="flex min-h-dvh items-center justify-center p-6">
        <p className="animate-pulse text-lg text-amber-600">載入中…</p>
      </main>
    );
  }

  return (
    <main className="min-h-dvh bg-amber-50 px-4 py-6 text-slate-800">
      <div className="mx-auto w-full max-w-xl">
        {view.name === 'home' ? (
          <HomeView
            topics={topics}
            wordCount={content.words.length}
            learnedCount={learnedIds.size}
            onSelect={(topicId) => setView({ name: 'topic', topicId })}
          />
        ) : null}

        {view.name === 'topic' ? (
          <TopicView
            topic={topics.find((t) => t.id === view.topicId)}
            words={deck}
            onSpeak={speak}
            onExit={() => setView({ name: 'home' })}
            onEnterCards={() => setView({ name: 'cards', topicId: view.topicId, index: 0 })}
            learnedIds={learnedIds}
            canQuiz={quizPool.length >= MIN_CHOICES}
            onStartQuiz={() => {
              if (quizPool.length < MIN_CHOICES) {
                warn('UI', 'QUIZ-UNAVAILABLE', '題庫不足 4 個字，無法出題', { pool: quizPool.length });
                return;
              }
              if (deck.length < MIN_CHOICES) {
                warn('UI', 'QUIZ-POOL-FALLBACK', '主題字太少，改用全部單字出題', {
                  topic: view.topicId,
                  topicWords: deck.length,
                  pool: quizPool.length,
                });
              }
              setView({ name: 'quiz', topicId: view.topicId, seed: Date.now() });
            }}
          />
        ) : null}

        {view.name === 'quiz' ? (
          <QuizView
            pool={quizPool}
            distractorTopic={distractorTopic}
            seed={view.seed}
            onSpeak={speak}
            onRecord={(wordId, correct) => {
              progress.record(wordId, correct);
              info('Core', 'PROGRESS', '已記錄作答', {
                wordId,
                correct,
                correctTotal: progress.get(wordId)?.correct,
                learned: progress.isLearned(wordId),
              });
            }}
            onExit={() => setView({ name: 'topic', topicId: view.topicId })}
          />
        ) : null}

        {view.name === 'cards' ? (
          <CardDeckView
            words={deck}
            index={view.index}
            onNavigate={(next) =>
              setView({ name: 'cards', topicId: view.topicId, index: nextIndex(next, deck.length, 0) })
            }
            onSpeak={speak}
            onExit={() => setView({ name: 'topic', topicId: view.topicId })}
          />
        ) : null}
      </div>
    </main>
  );
}
