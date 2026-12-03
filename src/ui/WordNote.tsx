interface Props {
  /** words.xlsx 的 note 欄（義項來源、取第幾種讀音、圖片來源…）；空值就不顯示 */
  note: string | null;
  /** 卡片模式要置中、列表頁靠左 */
  align?: 'left' | 'center';
}

/**
 * 家長參考用的資料註記。
 *
 * 為什麼用 <details> 收起來：note 是「這筆資料怎麼來的」（自動草稿、取了詞典第幾義、
 * 哪一種讀音），對小孩是噪音，對家長/老師才是資訊。預設收合 → 不干擾小孩，
 * 需要時點一下就看得到，也不必為了顯示它另外做一個頁面。
 */
export function WordNote({ note, align = 'left' }: Props): React.JSX.Element | null {
  if (!note) {
    return null;
  }
  // note 用「；」分段（產生資料時就是這樣串的），拆成清單比一整串好讀。
  // 「圖：Twemoji 1f43b」這種是開發用的追溯資訊（哪張圖對到哪個 codepoint），
  // 對家長沒有意義 → 過濾掉；「規則判定無疑義」等於什麼都沒說，也丟掉。
  const lines = note
    .split('；')
    .map((line) => line.trim())
    .filter((line) => line.length > 0)
    .filter((line) => !line.startsWith('圖：Twemoji'))
    .filter((line) => line !== '自動草稿：規則判定無疑義');

  // 過濾後沒內容就整個不渲染。若在過濾前就 return（第一版的做法），
  // 會留下一個「ℹ️ 家長參考」但點開空無一物的 details（實測 34 張卡全中）。
  if (lines.length === 0) {
    return null;
  }

  return (
    // text-sm（14px）而不是 text-xs：家長多半在手機上看，12px 太吃力
    <details className={`w-full text-sm text-slate-600 ${align === 'center' ? 'text-center' : ''}`}>
      <summary className="cursor-pointer list-none select-none py-1 text-slate-600 marker:content-none">
        ℹ️ 家長參考
      </summary>
      <ul className={`mt-1 space-y-0.5 ${align === 'center' ? 'inline-block text-left' : ''}`}>
        {lines.map((line, index) => (
          <li key={index}>・{line}</li>
        ))}
      </ul>
    </details>
  );
}