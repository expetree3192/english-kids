interface Props {
  onClick: () => void;
  label: string;
  emoji?: string;
  variant?: 'primary' | 'ghost';
  className?: string;
  ariaLabel?: string;
}

/**
 * 觸控目標最小 56px（min-h-14）：兒童手指的誤觸率在那個尺寸以下會明顯上升。
 * 所有按鈕都掛在 click 上而不是 hover —— 手機沒有 hover。
 */
export function SpeakButton({
  onClick,
  label,
  emoji = '🔊',
  variant = 'primary',
  className = '',
  ariaLabel,
}: Props): React.JSX.Element {
  const palette =
    variant === 'primary'
      ? 'bg-amber-500 text-white active:bg-amber-600'
      : 'bg-white text-amber-700 ring-1 ring-amber-300 active:bg-amber-50';

  return (
    <button
      type="button"
      onClick={(event) => {
        event.stopPropagation();
        onClick();
      }}
      aria-label={ariaLabel ?? label}
      className={`flex min-h-14 items-center justify-center gap-2 rounded-2xl px-5 text-lg font-bold ${palette} ${className}`}
    >
      <span aria-hidden="true">{emoji}</span>
      {/*
        whitespace-nowrap 不能省：在 4 欄的窄格（390px 手機 → 每格 84px）裡，
        中文的最小內容寬是「一個字」，flex 會把 label 壓成 14px 再逐字換行，
        畫面上就變成「上/一/張」直排（實測 textW=14 抓到）。
      */}
      <span className="whitespace-nowrap">{label}</span>
    </button>
  );
}