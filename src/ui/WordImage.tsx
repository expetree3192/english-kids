import type { WordImage as WordImageData } from '../core/types';
import { assetUrl } from '../services/dataSource';

interface Props {
  image: WordImageData;
  /** 給讀屏用的英文單字（emoji 也要有 alt，否則無障礙與 SEO 都是空的） */
  alt: string;
  className?: string;
  /**
   * 尺寸策略：
   * - `em`（預設）：圖 = 1em，跟著呼叫端的 `text-*` 字級走（單字卡用這個）
   * - `fill`：圖撐滿父容器（父層要有明確高度）。測驗選項用這個 ——
   *   選項格高度由 flex 決定，用 `em` 會出現「36px 圖放在 175×306 的空盒子裡」
   *   的狀況（實測只佔 3.6% 面積，看起來全是空白）。
   */
  fit?: 'em' | 'fill';
}

/**
 * 唯一懂「emoji 還是檔案」的元件。
 * Phase 2 要換成實拍圖／AI 插圖時，只改 CSV 的 image_type，這裡不用動。
 */
export function WordImage({ image, alt, className = '', fit = 'em' }: Props): React.JSX.Element {
  if (image.type === 'emoji') {
    // emoji 沒有檔案尺寸可撐，fill 模式用大字級近似；目前資料 0 個 emoji，這條只是保底
    return (
      <span
        role="img"
        aria-label={alt}
        className={`select-none leading-none ${fit === 'fill' ? 'text-7xl' : ''} ${className}`}
      >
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
      className={`${fit === 'fill' ? 'h-full w-full' : 'h-[1em] w-[1em]'} shrink-0 select-none object-contain ${className}`}
    />
  );
}