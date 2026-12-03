import type { Topic } from '../core/types';
import { WordImage } from './WordImage';

interface Props {
  topics: readonly Topic[];
  onSelect: (topicId: string) => void;
}

/** 首頁的主題格。字數為 0 的主題仍顯示但標示「準備中」，避免小孩點進去一片空白。 */
export function TopicGrid({ topics, onSelect }: Props): React.JSX.Element {
  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
      {topics.map((topic) => {
        const empty = topic.word_count === 0;
        return (
          <button
            key={topic.id}
            type="button"
            disabled={empty}
            onClick={() => onSelect(topic.id)}
            className={`flex min-h-32 flex-col items-center justify-center gap-1 rounded-3xl bg-white p-4 shadow-sm ring-1 ring-amber-200 ${
              empty ? 'opacity-40' : 'active:bg-amber-50'
            }`}
          >
            {/* 主題圖與單字圖走同一條渲染路徑：換成 Twemoji 後風格才跟卡片一致 */}
            <WordImage image={topic.image} alt={topic.name_en} className="text-4xl" />
            <span className="text-xl font-bold text-slate-800">{topic.name_zh}</span>
            <span className="text-base text-slate-600">{topic.name_en}</span>
            <span className="text-sm font-semibold text-amber-700">
              {empty ? '準備中' : `${topic.word_count} 個字`}
            </span>
          </button>
        );
      })}
    </div>
  );
}