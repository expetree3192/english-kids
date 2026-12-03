import type { Topic } from '../core/types';
import { TopicGrid } from '../ui/TopicGrid';

interface Props {
  topics: readonly Topic[];
  onSelect: (topicId: string) => void;
  wordCount: number;
  learnedCount: number;
}

export function HomeView({ topics, onSelect, wordCount, learnedCount }: Props): React.JSX.Element {
  return (
    <section className="space-y-5">
      <header className="space-y-1">
        <h1 className="text-3xl font-extrabold tracking-tight text-amber-700">英文單字圖卡</h1>
        <p className="text-sm text-slate-500">選一個主題，點圖片就會唸給你聽</p>
      </header>
      <TopicGrid topics={topics} onSelect={onSelect} />
      <p className="text-center text-sm text-slate-500">
        已學會 <span className="font-bold text-amber-700">{learnedCount}</span> / {wordCount} 個單字
      </p>
    </section>
  );
}