import type { WordImage as WordImageData } from '../core/types';
import { assetUrl } from '../services/dataSource';

interface Props {
  image: WordImageData;
  /** 給讀屏用的英文單字（emoji 也要有 alt，否則無障礙與 SEO 都是空的） */
  alt: string;
  className?: string;
}

/**
 * 唯一懂「emoji 還是檔案」的元件。
 * Phase 2 要換成實拍圖／AI 插圖時，只改 CSV 的 image_type，這裡不用動。
 */
export function WordImage({ image, alt, className = '' }: Props): React.JSX.Element {
  if (image.type === 'emoji') {
    return (
      <span role="img" aria-label={alt} className={`select-none leading-none ${className}`}>
        {image.value}
      </span>
    );
  }
  return (
    /**
     * 尺寸用 `1em` 而不是固定 px：呼叫端傳的是 `text-6xl` 這種**字級**類別，
     * emoji 會跟著字級放大，圖也要跟著同一個字級走，否則 Twemoji SVG 沒有
     * width/height（只有 viewBox），瀏覽器會用預設尺寸把卡片撐破。
     */
    <img
      src={assetUrl(image.src)}
      alt={image.alt || alt}
      loading="lazy"
      decoding="async"
      draggable={false}
      className={`h-[1em] w-[1em] shrink-0 select-none object-contain ${className}`}
    />
  );
}