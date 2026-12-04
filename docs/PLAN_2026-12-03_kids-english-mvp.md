# 兒童英文單字圖卡網站（Kids English Flashcards）— MVP 實作計畫

> 狀態：**全部完成：250 字 / 14 主題 / 500 音檔 / 已上線 https://expetree3192.github.io/english-kids/（Task 0–12）**
> 版本：v5（2026-12-03 — v5 加入 Task 7 出題核心與 QuizView 上線；v4＝Pages 部署；v3＝Task 1 與自我開發循環；v2＝決策與 Task 0；v1＝初稿）
> 目標讀者：實作者（含未來的 AI agent）＋ 家長（維護者）

**Goal:** 做一個給國小中年級（四年級程度）小孩用的靜態網頁：主題分類 → 圖片＋英文單字 → 點擊即發音，並附一個聽音選圖小測驗；資料由 CSV 驅動，新增單字不需要改程式。

**Architecture:** 純前端靜態 SPA（Vite + React + TypeScript）。資料在 build 前由 Python 腳本從 `data/*.csv` 編譯成 `public/data/*.json`，音檔由腳本一次性預生成為 MP3 放進 `public/audio/`。前端不呼叫任何 TTS API、不需要後端、可離線使用。核心邏輯（出題、洗牌、進度）寫成無副作用純函數，與 React 完全解耦。

**Tech Stack:** Vite 6 / React 19 / TypeScript 5 / Tailwind CSS 4 / Vitest / Python 3.14 + edge-tts（僅離線生成音檔用）

---

## 1. 需求與範圍

### 1.1 使用者與情境
- 使用者：1 位國小四年級小孩；家長（委託人）負責新增單字。
- 使用方式：大人陪同下，每天 5–10 分鐘。**主要裝置：PC 與手機**（無平板）。手機以防護最嚴格的 iPhone Safari 為基準設計：所有播放必須綁定使用者手勢、觸控目標 ≥ 56px、不得有 hover-only 互動。
- 難度基準：108 課綱「國小畢業口語 300 字詞、書寫 180 字詞」；四年級屬中年級，**首批只取最常見的具體名詞**（動物、食物、顏色、家人、身體、文具）。

### 1.2 MVP 一定要有（Phase 1）
| # | 功能 | 驗收條件 |
|---|---|---|
| F1 | 主題首頁 | 顯示 8 個主題卡（emoji + 中英名 + 字數），點擊進入 |
| F2 | 單字卡列表 | 該主題全部單字，每張卡：圖、英文、中文、喇叭按鈕 |
| F3 | 發音 | 點卡片或喇叭 → 立即出聲；再點同一張不疊音；支援「慢速」版本 |
| F4 | 卡片模式 | 一次一張大字卡，左右箭頭切換，適合親子共讀 |
| F5 | 聽音選圖測驗 | 播放單字音 → 4 張圖選 1 → 立即回饋（✓/✗ + 正確答案發音） |
| F6 | 學習進度 | 答對 3 次的字標記為「學會」；存在 localStorage；首頁顯示星星數 |

### 1.3 明確不做（Phase 1 YAGNI）
- 帳號、登入、雲端同步、家長後台
- 間隔重複演算法（SRS）、拼字題、錄音比對
- 多語系介面、付費語音、後端 API、資料庫
- 這些在架構上已預留接口（見 §5），但**第一版不寫**。

### 1.4 Phase 2 候選（等 Phase 1 真的被小孩用一週後再談）
SRS 複習排程、拼字題、例句填空、家長匯入新字精靈、PWA 離線安裝、注音/中文釋義朗讀。

---

## 2. 三個關鍵技術決策（含 trade-off）

### 2.1 發音：預生成 MP3 為主，Web Speech API 為備援

| 方案 | 品質 | 一致性（iPad/筆電/手機） | 離線 | 成本 | 延遲 | 結論 |
|---|---|---|---|---|---|---|
| A. 瀏覽器 `speechSynthesis` | 依裝置差異大 | **差**：iPad 是 Siri 音色、Windows 是另一套 | 視瀏覽器 | 0 | 首次須解鎖手勢 | 只當 fallback |
| **B. 預生成 MP3（edge-tts）** | 神經網路音色，`en-US-JennyNeural` 適合兒童教材 | **完全一致** | ✅ 本地檔 | 0（無需 API key） | 首播 ~50ms | **主方案** |
| C. 付費雲端 TTS（Azure / ElevenLabs） | 最好、可商用 | 一致 | ✅（一樣預生成） | 幾十元一次性 | 同上 | 需要商業授權或更高品質時再換 |

**決策：B 為主、A 為 fallback。** 理由：對兒童語言學習，「每次聽到的發音完全一樣」「點下去就出聲」「在阿公家沒網路也能用」比「音色是否最自然」重要得多。`edge-tts` 走的是非官方端點（風險見 §8），但我們**只生成一次並把 MP3 commit 進 repo**，之後執行期完全不依賴它。

**慢速版本**：不要用 `playbackRate = 0.75`（會連帶降 pitch，聽起來像壞掉）。用 `edge-tts --rate=-25%` 另外生成 `apple.slow.mp3`，是真正的慢速發音。

### 2.2 圖片：Phase 1 用 Emoji 大字，缺圖才補 SVG

| 方案 | 覆蓋率（四年級字彙） | 一致性 | 授權 | 工作量 |
|---|---|---|---|---|
| **A. Emoji 系統字型（Noto Color Emoji）** | 名詞 ~85%；動詞/形容詞 ~40% | 極佳（同一套風格） | 字型授權，無個別圖檔 | 0 |
| B. OpenMoji SVG | 高 | 佳 | CC BY-SA 4.0（需標註） | 中 |
| C. ARASAAC 圖卡 | 極高（專為兒童溝通設計） | 佳 | CC BY-NC-SA（非商業，家用可） | 中 |
| D. 網路搜圖 | — | **差** | **有法律風險，禁止** | — |

**決策：A 起步，B 補洞。** 資料層把圖片寫成 discriminated union，前端只透過 `<WordImage>` 渲染，未來換成實拍圖或 AI 插圖不必改其他程式：

```ts
type WordImage =
  | { type: 'emoji'; value: string }           // { "type":"emoji", "value":"🐶" }
  | { type: 'file'; src: string; alt: string }; // { "type":"file", "src":"/images/dog.webp", "alt":"a dog" }
```

> 反直覺但在兒童教材上是對的：**統一風格的 emoji 比混用不同來源的照片更容易辨識**。照片風格不一致會讓小孩分心去猜「這張圖在畫什麼」。

### 2.3 建置與部署：純靜態、資料編譯期固化

- 沒有後端，`npm run build` 產出 `dist/`。**部署定案：GitHub Pages**（實測 `gh auth status` → 已登入 `expetree3192`，token 具 `repo` + `workflow` scope，可直接建 repo 與 Actions workflow）。
- 站台網址將是 `https://expetree3192.github.io/english-kids/` → **`vite.config.ts` 必須設 `base: '/english-kids/'`**。

**⚠ 子路徑鐵律（v1 的設計缺陷，v2 修正）**
GitHub Pages 把網站掛在 `/english-kids/` 子路徑下，任何以 `/` 開頭的絕對路徑（`/audio/words/dog.mp3`）都會 404。因此：

1. `words.json` 內的所有路徑**一律寫相對路徑、不帶開頭斜線**：`audio/words/dog.mp3`、`images/dog.webp`。
2. 前端**只有 `services/` 層可以拼接 `import.meta.env.BASE_URL`**，`ui/` 不得自行組合資產 URL。
3. `public/data/*.json` 的 fetch 同樣走 `BASE_URL`：`fetch(import.meta.env.BASE_URL + 'data/words.json')`。
4. 在地開發（`npm run dev`）時 `BASE_URL === '/'`，同一份程式碼兩邊都能跑 —— 這就是「路徑一律相對」的驗證方式。

**部署管線**
- `public/.nojekyll`（避免 GitHub 的 Jekyll 處理干擾）。
- `.github/workflows/deploy.yml`：`actions/upload-pages-artifact` + `actions/deploy-pages`，push `main` 即部署。
- Pages CDN 會快取 JSON 約 10 分鐘。資料更新後要能看到新字，fetch 需帶 build id：`data/words.json?v=__BUILD_ID__`。
- 路由：MVP 只有 4 個畫面，用 `useReducer` 管 `view` 狀態，**不引入 react-router**（Pages 對 SPA 的 404 fallback 不友善，狀態式路由同時解決這個問題）。

### 部署現況（v4 已完成）

| 項目 | 結果 |
|---|---|
| repo | `expetree3192/english-kids`（public） |
| Pages | `build_type=workflow`，push `main` 自動部署 |
| 網址 | **https://expetree3192.github.io/english-kids/** |
| CI | Install → Typecheck → **產物與 CSV 同步檢查** → vitest → pytest → build → deploy 全綠 |
| 線上實測 | `[Data][LOAD] topics:8 words:9 audioPresent:18/18 ms:239`；真實點擊 → `[Audio][EVENT-PLAY]` **63ms**；ERROR 0 |
| 缺檔行為 | Pages 回 **404**（正確）；本機 `vite preview` 會用 index.html 回 200（驗證時要自己注意） |

**手機實機測試（還沒上 Pages 時用，現已不需要）**
```bash
npm run dev -- --host          # 監聽 0.0.0.0
# 手機連同一個 Wi-Fi，開 http://<PC-LAN-IP>:5173/english-kids/
# 本機實測 IP：192.168.124.15（會隨 DHCP 變，用 ipconfig 查）
```
注意：手機首次點擊才會發聲（瀏覽器 autoplay 政策），這是預期行為；若沒聲音先看 Console 的 `[Audio]` 記錄。

### 2.4 音檔後處理：生成後必須修剪靜音＋正規化響度（Task 0 實測結論）

實測 `en-US-JennyNeural` 生成 `dog`：**總長 1.872 秒，真正語音只有 0.42 秒**（`silencedetect`：0.222s 靜音 → 0.643s 語音結束 → 尾端 1.23 秒全靜音）。原封不動上線，「點一下 → 唸一個字 → 乾等 1.2 秒」體驗很差，連續點下一張卡也會卡頓。

**定案管線（每個音檔都跑，順序固定）**

| 步驟 | 工具 | 參數 | 實測效果 |
|---|---|---|---|
| 1. 生成 | `edge_tts` | `--voice en-US-JennyNeural --rate=+0%` | 24 kHz 單聲道，原始 11–13 KB |
| 2. 去頭尾靜音 | ffmpeg `silenceremove`（尾端用 `areverse` 反轉後再剪一次） | 門檻 -45dB；頭留 60ms、尾留 120ms | `dog` 1.872s → **0.595s** |
| 3. 響度正規化 | ffmpeg `loudnorm` | `I=-16:TP=-1.5:LRA=11` | 峰值 -7.6dB → **-1.8dB**，每字音量一致 |
| 4. 重新編碼 | `libmp3lame -b:a 64k` | 語音用 64kbps 足夠 | 每檔 **5–8 KB** |

**實測數據**

| 檔案 | 原始長度 | 處理後 | 大小 |
|---|---|---|---|
| `elephant` 正常 | 1.872 s | **0.770 s** | 6,764 B |
| `elephant` `-25%` | 2.232 s | **0.966 s** | 8,300 B |
| `dog` 正常 | 1.872 s | **0.595 s** | 5,228 B |

慢速／正常 = 0.966 / 0.770 = **1.254×**，與理論值 1.25 相符 → 證明「慢速」是真的放慢語速，不是 `playbackRate` 造成的變調。

**踩到的坑**：`--rate=0%` 會被 `edge_tts` 參數驗證拒絕（正則 `^[+-]\d+%$`），必須寫 `+0%`（或 `-0%`）。

**試聽檔（已套用上述管線）**：`docs/probe/elephant-{Jenny,Aria,Ana}.mp3`、`elephant-Jenny-slow.mp3`。

---

## 3. 資料設計（初始資料需要什麼）

### 3.1 首批規模
- **100 字 / 8 主題（定案）**。分配如下，總計 100：

| 主題 id | 中文 | 字數 | 說明 |
|---|---|---|---|
| `animals` | 動物 | 15 | 具體、emoji 覆蓋率高，最適合入門 |
| `food` | 食物與飲料 | 15 | 含 `ice cream` 這類複合詞 |
| `colors` | 顏色與形狀 | 10 | 基礎形容詞，可跨主題搭配出題 |
| `family` | 家人 | 10 | `mother / father / sister / brother…` |
| `body` | 身體 | 12 | 可延伸動作用語 `wash my hands` |
| `school` | 文具與學校 | 14 | 與課本重疊度最高 |
| `actions` | 動作 | 12 | emoji 表達最弱，Phase 2 補圖首選 |
| `numbers` | 數字 | 12 | 1–10 必收，再加 `eleven / twelve` |

- 100 字是**上限不是目標**：一天 8–10 字，兩週一輪。再往上加邊際效益低，而中文釋義與圖片的校對工時是線性成長。

### 3.2 來源依據（不自己編字表）
| 來源 | 用途 |
|---|---|
| 108 課綱英語文附錄五「基本 1,200 字詞」 | 選字範圍的天花板；優先從中挑 |
| 教育部「國小英語科基本學習內容」（110 年版，143 個基本字詞） | 中年級必會的**下限**，這 143 字一定要收 |
| GEPT Kids 參考字表（685 字，按主題分類） | 主題分組與難度排序的參考 |
| 學校課本（康軒/翰林/南一）該學期單字表 | 最終對齊「小孩現在正在學什麼」— **優先於以上全部** |

> 實務建議：先用課本當期單元 + 教育部 143 字交集開第一批 60 字。小孩會立刻有「這個我學過」的成就感，這是留存率的關鍵。

### 3.3 `data/words.xlsx`（唯一真相，人手編輯）

> **v6 變更（2026-12-03）**：從 CSV 改為 **xlsx**。原因：Excel 在中文 Windows 上直接開 UTF-8 CSV 會用 Big5 解讀 → 整個中文欄變亂碼（使用者實測貼圖）。xlsx 沒有編碼問題。
> `build_data.py` 兩種格式都支援，`locate_table()` 在**同名時優先取 xlsx**，並在 log 標明來源。
> 舊的 `data/*.csv` 已列入 `.gitignore`，避免「改了 A 卻讀 B」。

原始 CSV 範例（僅供理解欄位，實際檔案是 xlsx）：
```csv
id,word,pos,zh,topic,level,image_type,image_value,example_en,example_zh,ipa,note
dog,noun,狗,animals,1,emoji,🐶,A dog can run.,狗會跑。,/dɔɡ/,
cat,noun,貓,animals,1,emoji,🐱,The cat is sleeping.,貓在睡覺。,/kæt/,
apple,noun,蘋果,food,1,emoji,🍎,I eat an apple.,我吃一顆蘋果。,/ˈæpəl/,
swim,verb,游泳,actions,2,emoji,🏊,I can swim.,我會游泳。,/swɪm/,動詞用 emoji 表達較弱，Phase 2 補圖
```
欄位契約（`data/schema.json` 同步宣告，build 腳本強制驗證）：

| 欄位 | 型別 | 必填 | 規則（build 時 fail-fast） |
|---|---|---|---|
| `id` | string | ✅ | `^[a-z][a-z0-9_-]*$`，全表唯一 |
| `word` | string | ✅ | 只允許 `^[A-Za-z][A-Za-z \-']*$`（片語如 `ice cream` 允許） |
| `pos` | enum | ✅ | `noun\|verb\|adj\|adv\|pron\|prep\|num\|phrase` |
| `zh` | string | ✅ | 非空；繁體中文（禁止簡體殘留，見 §7） |
| `topic` | string | ✅ | 必須存在於 `topics.csv` |
| `level` | int | ✅ | 1–3（1=中年級入門） |
| `image_type` | enum | ✅ | `emoji\|file` |
| `image_value` | string | ✅ | emoji 或 `/images/xxx.webp`；為 `file` 時檔案必須存在 |
| `example_en` | string | ⭕ | ≤ 8 個單字（**硬檢查**）；「只用該 level 已收錄的字」是**軟規則**，字庫到 100 字才適用（見 `data/README.md`） |
| `example_zh` | string | ⭕ | 對應中文 |
| `ipa` | string | ⭕ | 給家長看，前端 MVP 不顯示 |

### 3.4 `data/topics.csv`
```csv
id,name_en,name_zh,emoji,order
animals,Animals,動物,🐾,1
food,Food & Drink,食物與飲料,🍎,2
colors,Colors & Shapes,顏色與形狀,🎨,3
family,Family,家人,👨‍👩‍👧,4
body,My Body,身體,🖐️,5
school,School Things,文具與學校,✏️,6
```

### 3.5 產出物（編譯後，commit 進 repo）
- `public/data/words.json`、`public/data/topics.json`
- `public/data/manifest.json`：記錄 `schema_version`、`content_hash`（**取代時間戳以維持冪等**）、音檔存在統計（`expected/present/missing[]`）、圖片來源統計。前端靠它決定要不要 fallback 到 Web Speech。
- `public/audio/words/{id}.mp3` 與 `{id}.slow.mp3`（100 字 × 2 × 平均 7 KB ≈ **1.4 MB**，64kbps 單聲道）

### 3.6 JSON 輸出格式（前端唯一介面）
```json
{
  "schema_version": 1,
  "topics": [{ "id": "animals", "name_en": "Animals", "name_zh": "動物", "emoji": "🐾", "order": 1, "word_count": 10 }],
  "words": [
    {
      "id": "dog", "word": "dog", "pos": "noun", "zh": "狗",
      "topic": "animals", "level": 1,
      "image": { "type": "emoji", "value": "🐶" },
      "example": { "en": "A dog can run.", "zh": "狗會跑。" },
      "ipa": "/dɔɡ/",
      "audio": { "normal": "audio/words/dog.mp3", "slow": "audio/words/dog.slow.mp3" }
    }
  ]
}
```

> **路徑一律相對、不帶開頭 `/`**。由 `services/audio` 以 `import.meta.env.BASE_URL + relPath` 解析，才能在 `https://expetree3192.github.io/english-kids/` 子路徑下正常運作（見 §2.3）。

---

## 4. 目錄結構（模組邊界）

```
D:\APP\Web\english-kids\
├─ data\                          # 人手編輯的原始資料（唯一真相）
│   ├─ words.csv
│   ├─ topics.csv
│   └─ schema.json
├─ scripts\                       # 資料編譯管線（Python，冪等）
│   ├─ build_data.py              # csv → json + 全欄位驗證（fail-fast）
│   ├─ gen_audio.py               # 缺的 MP3 才生成（skip if exists & hash match）
│   ├─ check_assets.py            # 缺圖/缺音/簡體字殘留報告
│   └─ requirements.txt           # edge-tts
├─ public\
│   ├─ audio\words\*.mp3          # 生成物，commit
│   ├─ images\*.webp              # 需要時才加
│   └─ data\*.json                # 生成物，commit
├─ src\
│   ├─ obs\                       # ★ 觀測層：logger（唯一碰 console/window 的地方）
│   │   └─ logger.ts              # [Area][TAG] 格式、環形緩衝、window.__kidsDiag
│   ├─ core\                      # ★ 純邏輯：不 import React / 不碰 DOM / 不 fetch
│   │   ├─ types.ts               # Word, Topic, Question, Progress 型別
│   │   ├─ deck.ts                # buildDeck(), shuffle(seeded)
│   │   ├─ quiz.ts                # makeQuestion(deck, rng) → Question
│   │   └─ progress.ts            # ProgressStore 介面 + createLocalProgress()
│   ├─ services\                  # ★ 外部資源邊界：都可替換
│   │   ├─ dataSource.ts          # loadContent(): Promise<Content>
│   │   └─ audio\
│   │       ├─ index.ts           # createAudioPlayer(manifest) — provider factory
│   │       ├─ filePlayer.ts      # 播 MP3、解鎖手勢、stopPeers（不疊音）
│   │       └─ speechPlayer.ts    # speechSynthesis fallback
│   ├─ ui\                        # ★ 只做呈現，不含業務邏輯
│   │   ├─ WordImage.tsx          # 依 WordImage union 渲染（唯一懂 emoji/file 的地方）
│   │   ├─ SpeakButton.tsx        # 喇叭按鈕（含 slow 長按/雙擊）
│   │   ├─ WordCard.tsx
│   │   ├─ CardDeck.tsx           # 一次一張的卡片模式
│   │   ├─ TopicGrid.tsx
│   │   ├─ QuizView.tsx
│   │   ├─ StarBar.tsx
│   │   └─ Layout.tsx
│   ├─ views\                     # 畫面組合（Home / Topic / Card / Quiz）
│   ├─ App.tsx                    # 只有 view state + 資料載入
│   ├─ main.tsx
│   └─ styles\index.css
├─ tests\core\{deck,quiz,progress}.test.ts
├─ docs\
│   ├─ PLAN_2026-12-03_kids-english-mvp.md   # 本文件
│   └─ probe\elephant-*.mp3                  # Task 0 試聽樣本（音色決策用）
├─ .github\workflows\deploy.yml              # GitHub Pages 自動部署
├─ public\.nojekyll
└─ package.json / tsconfig.json / vite.config.ts   # vite base = '/english-kids/'
```

**依賴方向鐵律**：`ui → views → App → services → core`，且**任何層都可 import `obs`，`obs` 不 import 任何業務模組**。
`core` 不得 import React；`ui` 不得直接 `fetch`；音檔 URL 只能由 `services/audio` 產生。違反即為架構回歸（可用 `dependency-cruiser` 或 code review 擋）。

> `obs/` 是 v3 新增的層。理由：logger 天生要碰 `console`/`window`，放進 `core` 就破壞「core 純函數」這條鐵律。獨立成觀測層後，core 保持乾淨、log 也能被所有層使用。

---

## 5. 擴展點（未來要加功能時改哪裡）

| 想加的功能 | 只需改 | 不用改 |
|---|---|---|
| 新增單字 | `data/words.csv` 加一列 → `npm run data` | 任何 `.tsx` |
| 新增主題 | `data/topics.csv` 加一列 | 任何 `.tsx` |
| 新題型（拼字、例句填空） | `core/quiz.ts` 加一個 generator + `QuizView` 加一個分支 | 資料、音訊層 |
| 換更好的語音（Azure） | `scripts/gen_audio.py` 的 provider | 前端全部 |
| 換圖片風格（實拍/AI 插圖） | 只換 `public/images/*` + CSV 的 `image_type` | 除了 CSV 以外全部 |
| 加 SRS 複習排程 | `core/progress.ts` 加 `dueWords()`；新 view | 音訊、圖片層 |
| 帳號/雲端同步 | 新增 `services/progress/remoteStore.ts` 實作同一介面 | core、ui |
| 多語系（爸媽講台語？） | 資料加 `zh_Hant` / `nan` 欄位 + i18n | core 邏輯 |
| 打包成手機 App | PWA（`vite-plugin-pwa`）或 Capacitor 包同一份 `dist/` | 全部程式碼 |

---

## 6. 實作任務（bite-sized，含驗證指令）

> 每個 Task 完成即 commit。`npm run data` = `python scripts/build_data.py && python scripts/gen_audio.py && python scripts/check_assets.py`

### Task 0：可行性驗證 — ✅ **已完成（2026-12-03 15:48）**

實測環境與結果：
- `D:\APP\Web\english-kids\.venv`（Python 3.14.9）安裝 `edge-tts 7.4.2` 成功，無需 API key。
- 生成 4 個檔案全數成功（`dog`、`dog` -25%、`A dog can run.`、`ice cream`），EXIT CODE 0。
- 原始輸出：MP3 / 24 kHz / 單聲道 / 11–13 KB / 1.87–2.23 s。
- 後處理（去靜音 + loudnorm + 64k 重編碼）後：0.595–0.966 s / 5–8 KB。
- 慢速比例實測 1.254×（理論 1.25）。
- 工具鏈確認：`ffmpeg` / `ffprobe` 可用；`gh` 已登入且有 `repo`+`workflow` scope → GitHub Pages 可自動部署。

**結論：走 edge-tts 方案，不啟用 Azure 備案。** 備案仍保留在 §8 風險表（端點失效時切換）。

教訓：`--rate=0%` 非法（須 `+0%`）；`tr -d '+-%'` 在 bash 會被當字元範圍而報錯，腳本內不要用。

### Task 1：專案骨架 — ✅ **已完成（2026-12-03 16:02）**

實作方式調整：**不跑 `npm create vite`**（專案目錄已有 `.venv`/`data`/`docs`，CLI 會卡在「目錄非空」的互動詢問）。改為手寫 `package.json` + `tsconfig.json` + `vite.config.ts` + `index.html` + `src/*`，全部可控且可重跑。

實測結果（全部 exit 0）：

| 檢查 | 指令 | 結果 |
|---|---|---|
| 依賴 | `npm install` | 57 packages / 19s |
| 型別 | `npm run typecheck` | exit 0（TS 7.0.2 + `noUncheckedIndexedAccess`） |
| 單元測試 | `npm test` | **7 passed**（logger 格式/環形緩衝/統計對帳/clear） |
| 建置 | `npm run build` | 259ms，`dist/` JS 223.85 kB（gzip 70.72）、CSS 10.08 kB |
| dev server | `npm run dev` | ready in 732ms，`http://localhost:5173/english-kids/` → 200 |
| 瀏覽器渲染 | CDP 擷取 | `main` 背景 `oklch(0.987 0.022 95.277)`＝amber-50、按鈕高 **56px**、圓角 16px、`#root` 有 1 個子節點 |
| 子路徑 | `npm run preview` + curl | `/english-kids/` → 200；兩個 asset 皆 200；根路徑 `/` → 302 導向 base |

版本組合：React 19.3.1 / Vite 8.4.1 / TypeScript 7.0.2 / Vitest 5.1.2 / Tailwind 4.3.5 / Node 22.23.2。

### Task 2：資料契約與樣板資料 — ✅ **已完成（2026-12-03 16:2x）**

產出：`data/schema.json`（JSON Schema 2020-12）、`data/topics.csv`（8 主題）、`data/words.csv`（**9 個樣板字，8 主題各至少 1 字**）、`data/README.md`（給家長看的編輯說明）。

> 偏離計畫：原訂 6 個樣板字，改為 9 個並讓 8 個主題全部有字 —— 否則 Task 3 無法測「每個主題的列表路徑」。

驗收（用一次性探針跑，非交付物；Task 3 會把同一組規則寫成 `build_data.py`）：

| 檢查 | 結果 |
|---|---|
| 8 主題 / 9 單字通過 `schema.json` 驗證 | PASS |
| 檔案無 UTF-8 BOM、欄位順序與契約一致 | PASS |
| id 唯一、topic FK 存在、order 連續 1..8 | PASS |
| **負向測試（紅綠自證）** | 故意塞 6 種壞資料 → **FAIL(6)，全部指名到行號與 id**；還原後 PASS |
| 原檔 md5 未受污染 | `494e59995980e0a85ad0ba368a60afce` 前後一致 |

負向測試涵蓋的 6 個陷阱：`level=9` 超界、`topic=nosuch` 不存在、重複 `id`、`zh` 含簡體「会」、例句 10 個單字、`word` 含非法字元。

### Task 3：`build_data.py`（TDD + fail-fast）— ✅ **已完成（2026-12-03 16:37）**

產出：`scripts/build_data.py`（契約驅動編譯器）、`tests/test_build_data.py`（**25 個測試**）、`tests/conftest.py`、`pytest.ini`、`scripts/requirements.txt`。

實測結果：

| 檢查 | 結果 |
|---|---|
| `pytest`（.venv） | **25 passed / 1.04s** |
| 真實資料建置 | 8 主題 / 9 單字 / `content_hash=sha256:c28ab809db0c…` / exit 0 |
| 冪等（連跑兩次比 md5） | `manifest/topics/words.json` 三個檔 md5 **完全相同** |
| 無 CRLF、檔尾有 LF | 三檔 `CR=0`、`ends_with_LF=True` |
| 失敗時不留半套輸出 | `test_no_partial_output_written_on_failure` 綠 |
| 前端未受影響 | `tsc --noEmit` exit 0、vitest 7 passed |

**紅測試（驗證器有牙）共 13 個**，每個對應一種壞資料：缺必填欄、重複 id、未知 topic、非整數 level、level 超界、例句超 8 字、簡體字、表頭順序錯、BOM、缺結尾換行、order 不連續、圖片檔不存在、`schemaVersion` 不符。

**兩個偏離計畫的設計決定**：

1. `manifest.json` 用 `content_hash`（sha256）取代「生成時間」—— 時間戳會讓每次輸出都不同，直接摧毀冪等性。指紋同時是「內容沒變」的證明。
2. JSON 拆成 `words.json` / `topics.json` / `manifest.json` 三檔（§3.6 原本畫成單一檔）。前端可以只載入需要的那份，且 manifest 讓「音檔缺幾個」變成可查詢的資料。

**驗證哲學**：契約用**真實的** `data/schema.json` 驗（不用測試專用假 schema）；輸出決定性用兩條獨立證明（連跑兩次比位元組 ⊂ 換列序比 hash）。

### Task 4：`gen_audio.py`（冪等 + 後處理）— ✅ **已完成（2026-12-03 16:56，Jenny 音色）**

產出：`scripts/gen_audio.py`、`tests/test_gen_audio.py`（**12 個測試**）、`public/audio/words/*.mp3`（**18 檔**）、`scripts/__init__.py`。

實測結果（9 個字 × 正常/慢速）：

| 檢查 | 結果 |
|---|---|
| 首次生成（打真 edge-tts） | 18 檔 / **28.5 s** / `generated:18, repaired:0, skipped:0` |
| 第二次執行（冪等） | **`全部音檔已存在且合格，未呼叫 TTS` `skipped:18`** / 11.7 s |
| 長度 | 0.490–0.680 s（正常）／0.610–0.850 s（慢速），全部落在 0.20–1.80 s |
| 峰值 | −1.7 ～ −3.9 dB，全部 ≤ −1.5 dB（小喇叭不破音） |
| 慢速比例 | **1.22–1.25×**（`SLOW-CHECK` 零警告） |
| 檔案總量 | 18 檔 **97.3 KB**（平均 5.4 KB/檔） |
| 測試 | 37 passed（25 build_data + 12 gen_audio） |

**三個偏離計畫的決定（都有實測依據）**：

1. **既有檔不合格時「自我修復」而不是 raise**：計畫寫「列為不合格並 raise」，但那樣每次都要人工介入。改成先驗收（不合格就重生）→ 既保留冪等、又能自癒。測試 `test_run_repairs_invalid_existing_file` 用 3 秒靜音檔驗證。
2. **長度上限放寬到 1.8 s**（計畫 1.6 s）：片語如 `ice cream` 合理會超過 1.6。
3. **併發改成「分批 gather」而非 Semaphore**：原本的 `asyncio.Semaphore` 在循序 `await` 下完全沒作用（見 finding 25）。

**驗收指令（可重跑）**：`scripts/verify_audio.py`（在 scratch）與 `pytest tests/test_gen_audio.py`；逐檔表格見 `logs/gen_audio.log`。

### Task 5：`services/dataSource.ts` + `types.ts` — ✅ **已完成**

產出 `src/core/types.ts`、`src/services/dataSource.ts`。
- 唯一 fetch 出口，全部走 `import.meta.env.BASE_URL`（`assetUrl()` 對以 `/` 開頭的路徑直接 throw）。
- 形狀驗證 fail-fast：缺 id/word/image/audio/topic、schema_version 不符、孤兒 topic 都會拋 `DataLoadError` 並寫 `[Data][LOAD-FAIL]`。
- 實測：`[Data][LOAD] 內容載入完成 {topics:8, words:9, audioPresent:18, audioExpected:18, ms:15}`。

### Task 6：`core/deck.ts`（純函數 + 決定性洗牌）— ✅ **已完成**

`mulberry32` / `shuffle` / `buildDeck` / `countByTopic` / `topicsWithCounts` / `nextIndex`，全部無副作用、不改動輸入。
`tests/deck.test.ts` **12 個測試**（同 seed 同序列、不同 seed 不同序列、洗牌不增減元素、不修改輸入、空牌組 `nextIndex` 要爆錯）。

實測：`npm test` → **19 passed**（7 logger + 12 deck）。

### Task 7：`core/quiz.ts`（純函數）— ✅ **已完成**

產出 `src/core/quiz.ts` + `tests/quiz.test.ts`（**11 個測試**，其中一個跑 200 次隨機抽樣檢查不變式）。

- `makeQuestion(pool, rng, options)` / `buildQuizRound(pool, count, rng, options)` / `isCorrect(question, choiceId)`。
- 題庫 < 4 個字 → **throw**（不回 null、不出殘缺題）；重複 id 會先去重再判斷。
- `choices` 恆為 4 個、id 不重複、必定含答案；`buildQuizRound` 一輪內不重複問同一個字。
- 選項命名修正：`preferTopic` → **`distractorTopic`**。原名字讓人以為「答案也限定該主題」，實際只影響干擾項；測試紅了才發現語意模糊（見 finding 36）。

驗收：`npm test` → **31 passed**（7 logger + 12 deck + 11 quiz + 1 其他）。

### Task 8：`services/audio/filePlayer.ts` — ✅ **已完成（合併成 `services/audio.ts`）**

單一 `createAudioPlayer()`：`unlock()`（**獨立** element 播靜音，避免與播放搶 src）、`speak(word,{slow})`（先 stop 再播，不疊音）、缺檔或播放失敗時降級 `speechSynthesis`。
實測（真實滑鼠事件點擊）：點擊 → `[Audio][PLAY]` → **69ms** 後 `[Audio][EVENT-PLAY]`（元素真的開始播放）；連續換檔不再誤觸 fallback。

### Task 9：UI — Home / Topic 兩頁 — ✅ **已完成**

`ui/WordImage`（唯一懂 emoji/file 的元件）、`ui/SpeakButton`、`ui/WordCard`、`ui/TopicGrid`、`views/HomeView`、`views/TopicView`。
實測：8 個主題卡（emoji + 中英名 + 字數）、每張單字卡可點擊播放；手機 390×844 下主題卡 173×152px、按鈕 ≥ 56px。

### Task 10：UI — CardDeck ＋ QuizView

**已完成**：`views/CardDeckView`（一次一張大字卡、四個控制鍵一列、鍵盤 ←/→ 切卡）。
實測（429px 高的矮視窗，故意當壓力測試）：所有按鈕都在視窗內、`docH === vh` 不需捲動；鍵盤 `→` cat→dog、`←` dog→cat。

**已完成（10b）**：`views/QuizView`（聽音選圖 4 選 1）。
- 流程：聽一次 → 4 張圖選 1 → 立即回饋（答對 ✓ 並再唸一次；答錯只標出正確答案並唸它，不扣分不變紅）→ 下一題 → 結果頁（答對 N/6）→ 再玩一次（原地換題，不回首頁）。
- 主題字不足 4 個時自動退回全部單字出題，並記 `[UI][QUIZ-POOL-FALLBACK]`（實測：動物只有 2 個字 → poolSize 9）。
- 實測（production build）：6 題答案不重複、計分正確、走完結果頁、再玩一次回到 1/6 ⭐0、ERROR 0。

### Task 11：`core/progress.ts` + localStorage — ✅ **已完成（2026-12-03 18:20）**

產出 `src/core/progress.ts` + `tests/progress.test.ts`（**13 個測試**）。
- `record / isLearned(答對 3 次) / learnedIds / learnedCount / reset / subscribe`，storage 以介面注入 → 測試在 node 就能跑，不需要瀏覽器。
- 壞資料（JSON 壞、`schemaVersion` 不符、欄位型別錯、負數）→ **重置並記 WARN**，不讓 App 掛掉；寫入失敗（無痕模式／配額）→ 只記 WARN，作答流程照常。
- UI：測驗作答寫入進度；首頁顯示「已學會 N / 9」；學會的字卡改 ⭐ 並加深綠框。

**實測（線上正式網址）**：
| 檢查 | 結果 |
|---|---|
| 清空後首頁 | 已學會 0 / 9 |
| 一輪 6 題全對 | localStorage 6 筆 `correct=1` |
| 重新載入 | 6 筆完整保留（`{three:1, mother:1, dog:1, pencil:1, apple:1, cat:1}`） |
| 把 dog/cat 設為 `correct=3` 後重載 | 首頁 **2 / 9**、兩張卡出現 ⭐ |
| 邊界 | `correct=2` 不算學會（實測 dog=2 時仍顯示 🔊 與琥珀框） |
| ERROR | 0 |

### Task 12：資料補到 100 字 + 中文校對 + 驗收 — ✅ **已完成（2026-12-03 20:0x）**

**最終規模（v6）**：`data/words.xlsx` **250 列**、`data/topics.xlsx` **14 個主題**、音檔 **500 檔（2.97 MB）**。

| 主題 | 字數 | | 主題 | 字數 |
|---|---|---|---|---|
| animals 動物 | 28 | | clothes 衣服 | 16 |
| food 食物 | 28 | | weather 天氣 | 12 |
| actions 動作 | 30 | | transport 交通工具 | 16 |
| school 文具學校 | 24 | | feelings 感覺 | 12 |
| colors 顏色形狀 | 16 | | time 時間 | 12 |
| body 身體 | 16 | | jobs 職業 | 12 |
| numbers 數字 | 16 | | family 家人 | 12 |

**產出**：`scripts/build_data.py`（xlsx + 2 條新硬驗證）、`tests/test_xlsx_source.py`（6 測試）。

**義項選擇由 AI 完成**（使用者要求），並與 ECDICT 首義比對：

| 項目 | 數字 |
|---|---|
| 新增單字 | **91**（動物 13／食物 14／顏色 9／家族 9／身體 11／文具 13／動作 11／數字 11） |
| 總字數 | **100**（8 主題：15/15/10/10/12/14/12/12） |
| 與 ECDICT 首義不同 | **40 / 91** |
| 其中真正的義項或詞性修正 | 約 14 個（`ruler` 統治者→尺、`bag` 袋子→書包、`pen` 鋼筆→原子筆、`drink` 飲料→喝、`sleep` 睡眠→睡覺、`play` 遊戲→玩、`circle` 圓周→圓形…） |
| 其餘差異 | 台灣口語化（`父親`→爸爸、`祖母`→奶奶、`褐色`→棕色的、`教師`→老師、`一(個)`→一） |

每一列的 `note` 欄都寫了「ECDICT首義：X → 已改為Y」，家長只需複查那 40 列。

**同字兩義的坑**：`orange`（橘子）與 `orange`（橘色）發音相同、聽音選圖兩張都成立 → 顏色版改成形狀字（`star`）。已寫進 `data/README.md` 的軟規則。

**新字 `ipa` 一律留空**：ECDICT 的音標不是標準 IPA（`'æpl`、`bә'nɑ:nə` 用西里爾字母），寧可空著。

**中文釋義的來源決策（2026-12-03 實測）**

| 來源 | 有中譯 | 授權 | 實測結論 |
|---|---|---|---|
| 108 課綱附錄五字彙表 | ❌ **沒有** | 政府文件 | 純字母排序、只有英文，不能當中譯來源 |
| LTTC GEPT Kids 參考字表（685 字） | ✅ | **著作權屬 LTTC** | 有主題分類與中譯，但**不能抄** |
| **ECDICT**（skywind3000） | ✅ | **MIT** | 27/27 命中率；可用但需前處理 |
| 埃森美語整理版 | ✅ | 自撰，有著作權 | 不能抄 |

ECDICT 實測（本機 63 MB CSV）得到四個必須處理的問題：

1. **譯文用字面 `\n` 分隔語意**（不是真換行）→ `translation.replace('\\n', '\n')` 才能切行。
2. **首義項常不是兒童需要的義項**：`ruler` → 「統治者」（文具主題要的是「尺」）、`dog` → 「狗, 壞蛋」、`red` → 4 個義項。14 個抽樣字裡 **12 個需要人看一眼**。
3. **音標不是 IPA**：`'æpl`（缺重音符號）、`bә'nɑ:nә`（用西里爾字母 ә）→ **不能填進 `ipa` 欄位**；新字先留空（schema 允許），或用 CMUdict 轉。
4. **混雜領域標記**：`[网络]`、`[医]`、`[计]` 行要先濾掉。

**結論**：字典能省「打字」，省不了「挑義項」。作法＝`scripts/draft_words.py` 產出 `data/words.draft.csv`（英文／首義／主題／`⚠請確認` 標記），由家長校對中文後存回 `words.csv`。91 字估計 5–10 分鐘。
`python scripts/check_assets.py` → 0 缺圖、0 缺音、0 簡體字。
人工檢查：中文釋義全部由人看過（**不接受未校對的機翻**）。

---

## 7. 測試與驗證

| 層級 | 工具 | 內容 |
|---|---|---|
| 資料 | pytest / assert 腳本 | 欄位契約、唯一性、主題存在、圖片/音檔存在 |
| 核心邏輯 | Vitest | 洗牌決定性、出題不變式、進度序列化 |
| 型別 | `tsc --noEmit` | `npm run typecheck` 必須 0 error |
| 音檔 | `ffprobe` + `volumedetect` | 每檔 0.25–1.6 s、峰值 ≤ -1.5 dBFS、頭尾靜音各 ≤ 0.2 s |
| 子路徑 | 瀏覽器 devtools | 部署到 Pages 後 Console/Network **零 404**（驗證 §2.3 相對路徑鐵律） |
| 手動 | 瀏覽器 | iPhone Safari（實機）＋ Android Chrome ＋ PC Chrome，375 / 768 / 1280 px |
| 文字 | `check_assets.py` | 簡體字掃描（用 opencc 或字表比對），避免「狗」打成「狗」這類混用 |

**MVP 完成的定義（DoD）**
1. `npm run typecheck && npm test && npm run build` 全部 exit 0
2. 飛航模式下發音正常（證明音檔是本地的）
3. 點擊到出聲 < 200 ms（本地檔）
4. 60 字全部有圖有音，中文釋義 100% 人工校對
5. 手機實機（iPhone Safari 與 Android Chrome）各連點 10 次都有聲、無疊音
6. GitHub Pages 上線後 Network 面板零 404
7. 小孩實際試用 10 分鐘，不用教就會點

---

## 7.5 自我開發循環（themed log → 讀 LOG → 修正 → 再跑）

Task 1 已把這條循環的設備裝好。之後每個 Task 都走同一套：**改 → 跑 → 關 → 讀 LOG → 只依 LOG 的實際值修正**。

### 三條證據通道（互補，缺一會盲）

| 通道 | 檔案／入口 | 內容 | 用途 |
|---|---|---|---|
| A. dev server 磁碟 log | `logs/dev.log` | Vite 啟動訊息 ＋ **瀏覽器端 `console.warn`/`console.error` 的轉印** | 程式關掉後仍可讀；不需要瀏覽器就能拿到異常 |
| B. 結構化快照 | 瀏覽器 `window.__kidsDiag()` | `buildId / base / href / stats(byLevel, byTag) / entries[] / errors[]` | 一次取回全部訊號＋計數對帳，不必解析文字 |
| C. 自動化落地 | `logs/browser-console.log`、`logs/browser-diag.json` | 由 Hermes 瀏覽器自動化寫出 | 跨回合比對、貼 diff |

**Vite 8 的意外收穫**：`console.warn` / `console.error` 會被轉印到 dev server 的 stdout（實測 `logs/dev.log` 內出現 `[vite] (client) [console.error] …`）。所以 **WARN/ERROR 有磁碟副本**，但 `log/info/debug` 沒有 —— 要完整軌跡時走通道 B。

### 標準循環指令

```bash
# 1) 型別＋測試（每次改完必跑，快）
npm run typecheck && npm test

# 2) 起 dev server（背景、輸出進 logs/dev.log）
npm run dev 2>&1 | tee logs/dev.log &

# 3) 健康檢查（別假設起得來）
curl -s -o /dev/null -w "%{http_code}\n" http://localhost:5173/english-kids/   # 期望 200

# 4) 瀏覽器取證：window.__kidsDiag() 寫入 logs/browser-diag.json；觸發按鈕後再取一次

# 5) 關閉程式並「證明」真的關了
netstat -ano | grep ":5173.*LISTENING" | awk '{print $5}' | head -1
MSYS2_ARG_CONV_EXCL='*' taskkill /F /T /PID <pid>
curl -s -o /dev/null -w "%{http_code}\n" --max-time 3 http://localhost:5173/english-kids/   # 期望 000

# 6) 讀 LOG 再決定下一步（不憑印象改碼）
```

### 判讀對照表（本輪實測建立，之後直接套用）

| 看到的訊號 | 代表什麼 | 動作 |
|---|---|---|
| `[UI][MOUNT]` ×2 ＋ `[UI][UNMOUNT]` ×1（間隔約 2ms） | React StrictMode 開發模式刻意雙掛載 | **正常**，不是 bug；正式 build 不會 |
| `[App][BOOT] booting {"base":"/english-kids/"}` | base 正確注入 | base 若是 `/` → `vite.config.ts` 沒生效 |
| `byLevel.ERROR = 1` 且 tag ＝ `UI:PROBE-ERROR` | 刻意探針，證明擷取管線活著 | 忽略；同時確認 `byTag` 沒有非預期 tag |
| `errors: []`（陣列為空） | 沒有任何未捕捉例外 | 這才是「健康」的可驗證定義 |
| `[App][UNCAUGHT]` / `[App][UNHANDLED-REJECTION]` | 真的炸了 | 立刻修，並附該筆 entry 當證據 |
| 程式已關閉卻仍收到背景程序通知 | 通知是**延遲補送**的舊輸出 | 忽略通知，用 `netstat` ＋ `curl` 重新判死活 |

### 三個踩過的坑（別重踩）

1. **`taskkill //F` 在 git-bash 會被參數轉換吃掉**，回「無效的參數 '//F'」。必須寫 `MSYS2_ARG_CONV_EXCL='*' taskkill /F /T /PID <pid>`。
2. **dev server 的 PID ≠ npm 的 PID**：殺掉 `npm run dev` 的外殼後 vite 仍活著。要殺 `netstat` 上真正在 LISTENING 的 pid，殺完用 curl 期望 `000` 驗證。
3. **`document.title` 會被瀏覽器 harness 注入 emoji**（實測多出 `🐴`，但 `curl` 回來的 HTML 與源檔都沒有）。DOM 值與伺服器值不一致時，先 `curl` 對照伺服器原文，別誤判成自己程式污染。
4. **背景程序的 notify 通知會在程序結束後才補送**：實測 16:01 已確認關閉（curl 000 / 零 LISTENING），16:03 與 16:04 仍收到 `ready in` 與 `error` 兩筆通知，內容其實是 16:00:18 的舊輸出。**收到通知不等於程式還在跑**，一律用 `netstat` ＋ `curl` 判死活。
5. **不要用裸 `error` 當 notify pattern**：它會命中 Vite 轉印過來的任何 `console.error`，包含我們自己刻意觸發的 `PROBE-ERROR` 探針 → 假警報。要監控就比對具體 tag（如 `[App][UNCAUGHT]`），不要比對日誌等級字樣。

---

## 8. 風險與對策

| 風險 | 影響 | 對策 |
|---|---|---|
| `edge-tts` 走非官方端點，可能隨時失效 | 無法新增音檔 | 一次性生成後 commit；失效時改 Azure TTS（`gen_audio.py` 只換 provider） |
| iOS Safari 禁止自動播放 | 點擊沒聲音 | `unlock()` 在手勢內播靜音 buffer；所有播放都綁 click |
| 音檔在小喇叭太小聲 | 小孩聽不清 | 生成後用 `ffmpeg -af loudnorm=I=-16` 正規化（`gen_audio.py` 加一步） |
| 圖片風格不一致 | 注意力分散 | Phase 1 全 emoji，禁止混用照片 |
| 中文釋義誤譯 | 教錯小孩 | 人工校對為 DoD 條件；`check_assets.py` 只擋格式不擋語意，語意必須人看 |
| 功能膨脹 | 做不完、小孩不用 | §1.3 明確不做清單；Phase 2 等一週真實使用後再談 |
| **Pages 子路徑導致資產 404** | 全站破圖、沒聲音 | 路徑一律相對 + 只有 `services/` 拼 `BASE_URL`；上線後 devtools 檢查零 404（v1 缺陷已於 v2 修正） |
| **Pages CDN 快取 JSON** | 更新字表後看不到新字 | fetch 帶 build id query cache bust |
| **edge-tts 批量請求被限流（403）** | 生成中斷、manifest 半套 | 併發上限 4 + 指數退避；已生成的跳過；失敗即 raise 不寫 manifest |

---

## 9. 已定案的決策（v2）

| # | 問題 | 決定 | 對計畫的影響 |
|---|---|---|---|
| 1 | 主要裝置 | **PC + 手機**（無平板） | 以 iPhone Safari 為最嚴格條件；觸控目標 ≥ 56px |
| 2 | 部署方式 | **GitHub Pages** | `base: '/english-kids/'`、路徑全相對、Actions 自動部署（§2.3） |
| 3 | 首批字量 | **100 字 / 8 主題** | 200 個音檔 ≈ 1.4 MB；圖卡 emoji 為主（§3.1） |
| 4 | 專案路徑 | **`D:\APP\Web\english-kids`** | 已建立，含 `.venv` 與 Task 0 產物 |

### 仍待你決定（不阻塞開工，可在 Task 8 前給答案即可）
1. **音色**：`docs/probe/` 內有 Jenny（溫暖女聲，預設）/ Aria（較有表情）/ Ana（童聲）三個樣本，請試聽挑一個。
2. **GitHub repo 名稱**：計畫假設為 `english-kids`（→ `base: '/english-kids/'`）。若你想用 `expetree3192.github.io` 當根站台，`base` 要改成 `'/'`。
3. **注音/中文要不要也發音？** 目前設計只有英文發音，中文只顯示不唸。

---

## 附錄：v2 finding → 處置紀錄

| # | 來源 | finding | 處置 |
|---|---|---|---|
| 1 | v1 設計缺陷（自查） | JSON 用 `/audio/...` 絕對路徑，在 Pages 子路徑下必 404 | §2.3 子路徑鐵律；§3.6 改相對路徑；§7 加「零 404」驗收 |
| 2 | Task 0 實測 | `dog` 音檔 1.872s 中僅 0.42s 是語音，尾端 1.23s 靜音 | §2.4 定案四步後處理管線；Task 4 加驗收 |
| 3 | Task 0 實測 | `--rate=0%` 被參數驗證拒絕 | §2.4 註記須寫 `+0%`；Task 4 參數固定 |
| 4 | Task 0 實測 | 原始峰值 -7.6dB、各字音量不一致 | 加 `loudnorm I=-16:TP=-1.5`，實測 -1.8dB |
| 5 | Task 0 實測 | 慢速若用 `playbackRate` 會變調 | 改為生成 `-25%` 獨立音檔，實測 1.254× |
| 6 | 使用者決策 | 100 字 / 8 主題 | §3.1 主題分配表（15+15+10+10+12+14+12+12） |
| 7 | 使用者決策 | GitHub Pages | §2.3 部署管線、Actions workflow、快取策略 |
| 8 | 使用者決策 | PC + 手機 | §1.1 裝置基準、§7 加手機實機驗收 |
| 9 | Task 1 自查 | logger 要碰 `console`/`window`，放 `core/` 會破壞「core 純函數」鐵律 | 新增 `src/obs/` 觀測層；依賴方向改為「任何層 → obs，obs → 無」 |
| 10 | Task 1 實測 | Vite 8 會把瀏覽器 `console.warn/error` 轉印到 dev server stdout | §7.5 通道 A：ERROR/WARN 有磁碟副本，完整軌跡走 `__kidsDiag()` |
| 11 | Task 1 實測 | `taskkill //F` 在 git-bash 被參數轉換吃掉，程式殺不掉 | §7.5 坑 1：`MSYS2_ARG_CONV_EXCL='*'` |
| 12 | Task 1 實測 | dev server 的 PID ≠ npm 外殼 PID，殺錯對象會留下活著的 vite | §7.5 坑 2：殺 netstat 的 LISTENING pid ＋ curl 期望 000 |
| 13 | Task 1 實測 | 瀏覽器 harness 會注入 `🐴` 到 `document.title` | §7.5 坑 3：以 `curl` 的伺服器原文為準 |
| 14 | Task 1 決策 | `npm create vite` 在非空目錄會卡互動詢問 | 改為手寫骨架（可控、可重跑） |
| 15 | Task 2 實測 | CSV 每格都是字串，JSON Schema 的 `integer` 直接驗必失敗（第一次跑 17 筆假錯） | 顯式 `COLUMN_TYPES` 轉型後再驗；非數字 raise，禁止靜默變 0 |
| 16 | Task 2 實測 | `write_file` 產的 CSV 沒有結尾換行，append 會把最後一列與新列黏成一行 | 補結尾換行；Task 3 檢查檔尾是否為 `\n` |
| 17 | Task 2 實測 | 手打簡體黑名單 67 字就漏掉「会」，且無法人工核對 | 改 OpenCC `t2s`→`s2twp` round-trip 檢測 ＋ 台灣異體白名單（台/裡/著/麵/線）；需要 `opencc-python-reimplemented` |
| 18 | Task 2 實測 | 全域 `core.autocrlf=true` 造成 13 個檔案 CRLF 警告 | 加 `.gitattributes`（`* text=auto eol=lf`、二進位檔標記），跨機同步不會整檔 diff |
| 19 | Task 3 實測 | `Path.write_text` 在 Windows 把 `\n` 轉成 `\r\n`（實測 `b'a\r\nb\r\n'`），「輸出位元組相同」只在 Windows 成立 | 改 `write_bytes(text.encode())`；新增 `test_output_uses_lf_not_crlf` 釘住 |
| 20 | Task 3 實測 | 我寫的 `src.startswith('/')` 檢查永遠到不了（schema 的 pattern 先擋），是死分支 | 刪掉該分支；測試改為驗 schema 層訊息 |
| 21 | Task 3 驗證工具 | `grep -c $'\r'` 經多層 quoting 被吃掉，數到的是字母 `r`，誤報三檔都是 CRLF | 位元組層級一律用 Python `bytes.count(13)`，別用 shell 轉義 |
| 22 | Task 4 實測 | 暫存檔名 `*.mp3.tmp` 讓 ffmpeg 猜不到輸出格式，postprocess 全數失敗 | ffmpeg 參數明確加 `-f mp3` |
| 23 | Task 4 實測 | `validate_audio` 對 3 bytes 壞檔會拋例外（不是回報問題） | 先判 size 直接 return；probe 例外轉成 issue |
| 24 | Task 4 實測 | `action` 用「寫檔後檔案是否存在」判斷 → `generated` 永遠被記成 `repaired` | 進入 `process_job` 時先記 `existed` |
| 25 | Task 4 實測 | `CONCURRENCY` 是裝飾品：jobs 用循序 `await`，Semaphore 從未重疊 | 改「每批 N 個 `asyncio.gather`」＋阻塞的 ffmpeg 用 `asyncio.to_thread`（測試耗時 28.7s → 12.5s） |
| 26 | Task 4 量測 | 這台機器每次 spawn ffmpeg/ffprobe 固定約 **1.6 s**（與工作量無關），每 job 4 次 spawn ≈ 6.4 s | 合併 probe 為單次 spawn（README 的 Duration 行＋volumedetect 同一次讀），每 job 降到 2 次 |
| 27 | Task 4 測試 | 峰值斷言用猜的絕對值（以為 -12dB，實測 **-30.3dB**） | 改「音量放大 10 倍 → 峰值至少高 6dB」的相對性質測試 |
| 28 | Task 8 實測 | `loudnorm` 目標 −16 LUFS 對短字達不到（apple 只到 −18.39），原因是 `TP=-1.5` 削峰限制；18 檔落差 3.1 LU | 記錄為已知限制（crest factor 物理上限）；100 字重跑時再用 `acompressor` 降 crest 並由使用者耳朵驗收 |
| 29 | Task 8 實測 | 自動化用 `element.click()` 觸發時 `play()` 一律 `NotAllowedError`（合成事件沒有 user activation） | 驗證播放必須用 CDP `Input.dispatchMouseEvent`／`click_at_xy` 送**真實**事件，否則會誤判成程式壞掉 |
| 30 | Task 8 實測 | 換 `src` 後又設 `currentTime=0`，導致 `play()` 回 `AbortError` → 誤觸 fallback，**同時播瀏覽器語音與 MP3** | 移除多餘 seek；`AbortError` 且 `!audio.paused` 視為成功，不降級 |
| 31 | Task 9 實測 | 卡片模式的控制列落在視窗下方（429px 高視窗），小孩看不到要滑動 | 改用 `h-[calc(100dvh-3rem)]`＋卡片 `flex-1 min-h-0`＋四個控制鍵一列；例句在矮視窗隱藏 |
| 32 | Task 9 流程 | 我沒先 health check 就導航 → `ERR_CONNECTION_REFUSED`，白跑一輪 | 回落 §7.5 規則：`curl` 200 之後才 `goto_url` |
| 33 | Task 10b 實測 | 「下一題」按鈕 bottom=464 超出 429px 視窗，中心點在視窗外 → 點擊沒送到，六題都停在第一題（回饋文字看起來「答案一直是 dog」） | 改成固定高度 `h-[calc(100dvh-3rem)]`＋選項區 `flex-1 min-h-0 grid-rows-2`；回饋區 `shrink-0` |
| 34 | Task 10b 實測 | 「再玩一次」用 `window.location.reload()` → 整個 App 重置回首頁，不是重玩 | 改成元件內 `roundSeed` state，原地換一輪題目 |
| 35 | Task 10b 實測 | 把 `info()` 寫在 `useMemo` 裡 → StrictMode 下每輪記兩筆 `QUIZ-START`（副作用放在 memo 是 anti-pattern） | 移到 `useEffect`；用 production build 驗證 `MOUNT=1, QUIZ-START=1` |
| 36 | Task 7 測試 | `preferTopic` 語意模糊（只影響干擾項，不限制答案）→ 測試紅了才發現 | 改名 `distractorTopic` 並在 docstring 寫清楚 |
| 37 | 部署 skill | GitHub Pages 把 mp3 的 content-type 回成 `audio/mp3`，本機 preview 是 `audio/mpeg` | 驗收只斷言 `startswith('audio/')`；已寫回 skill `github-pages-deploy` |
| 38 | Task 11 測試 | `execute_code` 的直譯器沒有 `opencc`（只有專案 venv 有），在裡面跑含 OpenCC 的探針會 ModuleNotFoundError | 探針一律用 `./.venv/Scripts/python.exe` 執行 |
| 39 | Task 12 研究 | 108 課綱字表**沒有中譯**；LTTC GEPT Kids 有中譯但著作權屬 LTTC | 中譯改用 MIT 授權的 ECDICT，並保留人工校對關卡 |
| 40 | Task 12 研究 | ECDICT 的 `translation` 用字面 `\n` 分隔語意（不是真換行），直接 split('\n') 切不開 | 先 `replace('\\n','\n')` 再切行 |
| 41 | Task 12 研究 | ECDICT 首義項常不是兒童要的義項（`ruler`→統治者）、音標非標準 IPA（西里爾 `ә`） | 義項由 AI 逐字挑選；`ipa` 對新字留空 |
| 42 | Task 12 實測 | Excel 開 UTF-8 CSV 用 Big5 解讀 → 中文全變亂碼；且檔案被 Excel 鎖住刪不掉 | 改以 xlsx 為唯一真相（openpyxl）；CSV 列入 .gitignore |
| 43 | Task 12 實測 | `gen_audio.load_words()` 寫死讀 `words.csv` → 改成 xlsx 後只排了 **18 個 job**（舊 9 字） | 改用 `build_data.locate_table()` 共用來源選擇 |
| 44 | Task 12 實測 | 簡體偵測假陽性①：用 `s2twp` round-trip 會把「打開」詞彙化成「開啟」 | 只檢查「有簡繁對應」的字（`STCharacters.txt`），打/開 不在集合內 → 不再誤報 |
| 45 | Task 12 實測 | 假陽性②：改用字元級 `s2t` 會把「吃」轉成異體「喫」 | 同上：吃 不在 ST 集合內 |
| 46 | Task 12 實測 | 假陽性③：`家`（傢→家）、`面`（麵→面）這類兼用字會被誤判 | 同 44 的集合過濾；`面` 需**整串**轉換才抓得到（面包→麵包） |
| 47 | Task 12 實測 | `台` 會被判成簡體（OpenCC 轉成 臺） | 白名單 `台`（台灣通用寫法） |
| 48 | Task 12 驗證 | 上述規則用 26 個案例實測（含 6 個台灣慣用句、4 個簡體、3 個易混淆字）全數符合預期 | 寫成 `simplified_chars()` 的三段式規則＋docstring 說明每個坑 |
| 49 | Task 12 擴充 | README 的兩條「軟規則」其實會讓題目無解：同字兩義（發音相同）、同主題重複 emoji（兩個一樣的選項） | 升級為**硬驗證**＋各一個紅測試；build_data 另記 `[Data][TOPICS]` 各主題字數 |
| 50 | Task 12 擴充 | 首頁 14 個主題超過一屏，自動化點擊前沒捲動 → 點空（0 張卡） | 沿用 §7.5：一律先 `scrollIntoView({block:'center'})` 再取座標 |
| 51 | Task 12 抽驗 | 500 檔音檔隨機抽 12 檔：長度 0.44–1.14 s、峰值 −1.8～−4.4 dB、慢速比 1.18–1.28 | 全數合格；跨主題有 3 組 emoji 共用（🦷/🪑/✍️），因題目只在同主題內出題，可接受 |
| 52 | Task 13 實測 | `donut` 在 ECDICT 是「有這個字但 `translation` 空」→ 整列被跳過 | 加 `SPELLING_ALIASES`（donut→doughnut、yogurt→yoghurt…），只有主詞條沒義項時才啟用 |
| 53 | Task 13 實測 | 音標開頭有重音符：`pizza = 'pi:tsә`、`robot = 'rәubәt`；且 `owl = aul` 不是標準 IPA `aʊl` | a/an 判定改「先跳過非字母，再比對**子音**音素集合」（列母音清單必漏）；`an owl / a pizza / an hour` 全對 |
| 54 | Task 13 實測 | `mushroom` 詞典首義是「蘑菇形物」，不是「蘑菇」 | 描述性義項規則：義項以「形物/狀物/之物」結尾且存在更短前綴義項時丟棄 |
| 55 | Task 13 實測 | 不指定詞性時 `whale` 同時拿到名詞「鯨」與動詞「捕鯨」→「只有一個候選」永遠不成立，每個字都被標待確認 | 加 `TOPIC_DEFAULT_POS`（animals→noun、actions→verb、feelings→adj…）當過濾條件 |
| 56 | Task 13 實測 | 詞典釋義是大陸／書面用語：鱷梨、玉蜀黍、油炸圈餅、鯨 | 加 `TW_TERMS` 台灣用語對照表（只收不會誤用的），改寫原因寫進 `note` |
| 57 | Task 13 實測 | 食物樣板 `I like {word}.` 對可數名詞文法錯（`I like donut.`） | 可數→`This is {article} {word}.`、不可數（`MASS_NOUNS` 表）→`I like {word}.` |
| 58 | Task 13 實測 | `finalize_zh` 回傳 bool，呼叫端只能寫出「以符合顏色形容詞用法」這種牛頭不對馬嘴的說明 | 改回傳「調整原因」字串，note 直接引用 |
| 59 | Task 13 效能 | `gen_audio` 每個既有檔都 probe 一次（1.6 s/檔）→ 500 檔要 13 分鐘，加 5 個字也得等 13 分鐘 | 預設只檢查檔案大小；`--verify-existing` 才全掃；新增 `--ids` 只處理指定字（10 個 job = 15 秒） |
| 60 | Task 13 實測 | `review_senses` 直接拿簡體字典字比繁體釋義 → `鸟`≠`鳥`，88 列假警報 | 先 `s2twp` 轉繁再比，回到 119 差異 / 38 需複查 |

---

## Task 13：生產流程腳本化（零 token 加字）

**動機**：使用者未來還會持續加字詞／片語，每次都要 AI 重做「查字典、挑義項、選圖、寫例句」會一直燒 token。

**交付**（全部離線，不呼叫任何 LLM）：

| 指令 | 腳本 | 行數 | 職責 |
|---|---|---|---|
| `npm run add` | `scripts/add_words.py` | ~400 | 英文 → 完整一列（id/詞性/釋義/難度/emoji/例句），含 6 條衝突檢查 |
| `npm run dict` | `scripts/ecdict.py` | ~200 | ECDICT 查詢層（自動下載 63 MB 快取、義項解析、詞頻） |
| `npm run review` | `scripts/review_senses.py` | ~230 | 產出「字典首義 vs 目前釋義」複查 xlsx |
| `npm run check-audio` | `scripts/verify_audio.py` | ~110 | 音檔抽驗／指定字驗證 |
| — | `scripts/emoji_map.json` | 368 筆 | 單字 → emoji 對照表（未來加字先查這張） |
| — | `scripts/README.md` | — | 操作手冊＋已知坑 |

**驗證（實跑，不是宣稱）**：用工具真的加了 10 個字（動物 5 + 食物 5），
`260 字 / 14 主題 / 520 音檔`，10/10 音檔合格，pytest **95 passed**、vitest **44 passed**、typecheck 0、build 1.2 s。

**極限（誠實記錄）**：義項「對不對」rule 判斷不了，只能標出來讓人看（`note` 欄＋終端 ⚠ 清單）；
emoji 沒在表裡就跳過不亂塞。

---

## Task 14：片語主題 + 就地更新 + 容量評估

**交付**

| 能力 | 用法 | 實測 |
|---|---|---|
| 一行建主題 | `--create-topic "classroom,Classroom English,教室用語,🏫,16"`（5 欄，**id 必須明寫**） | 建了 greetings(15) / classroom(16) |
| 片語匯入 | `--manual-file data/inbox/greetings.tsv`（word/zh/emoji/例句） | 17 + 18 句，0 衝突 |
| 就地更新 | `--update`（同 id 取代，順序不動） | 修 35 個片語的大小寫，`updated` 正確、位置仍連續 |
| npm script | `npm run data/audio/add/review/check-audio/dict/verify` | **Windows cmd 不吃正斜線** → 全部改 `\\` |

內容：**16 主題 / 295 字 / 590 音檔**，片語主題測驗 `poolSize 17`、4 選項、答對正常。

**「Emoji 換成實圖」的容量評估（全部實測，非估算）**

| 每字成本 | 250 字 | 1000 字 | 2000 字 | 5000 字 |
|---|---|---|---|---|
| 現況 emoji（字型，0 B） | 0 MB | 0 MB | 0 MB | 0 MB |
| Twemoji SVG（實測 14 檔平均 2,073 B） | 0.5 MB | 2.0 MB | 4.0 MB | 9.9 MB |
| OpenMoji WebP 256px q75（實測 4,776 B） | 1.1 MB | 4.6 MB | 9.1 MB | 22.8 MB |
| OpenMoji WebP 512px q80（實測 10,725 B） | 2.6 MB | 10.2 MB | 20.5 MB | 51.1 MB |
| **音檔（每字 2 檔，實測平均 11.92 KB）** | **2.9 MB** | **11.6 MB** | **23.3 MB** | **58.2 MB** |

結論：**音檔一直是最大宗**，2000 字時 SVG 圖只佔音檔的 1/6；就算用 512px WebP，圖也只跟音檔相当。
單一主題頁（33 張卡）首次載入圖檔：SVG **66.8 KB**、WebP512 **345 KB**。
GitHub Pages 官方限制（實抓文件）：站台 ≤ 1 GB、頻寬 100 GB/月（soft）→ 2000 字全站約 27 MB，**完全不是容量問題**。

真正的成本是「git 歷史」與「手機流量」：每換一次圖 git 就多存一份舊 blob，
所以優先選 **SVG（文字可 diff、2 KB）**，只有動詞/抽象字（約 40 個）才用 512px WebP。
授權（實抓 LICENSE）：Twemoji 圖 = CC BY 4.0、OpenMoji = CC BY-SA 4.0，**都需要在頁尾標註**。

**已知限制**：片語主題不套例句樣板（會生出 `It is good morning.`）；片語沒有 IPA；
`--create-topic` 的 id 一定要跟 `--topic` 一致（先前用 name_en 推導踩過 `classroom_english`）。

---

## Task 15：emoji → Twemoji SVG（Phase 2A）

**動機**：emoji 會隨作業系統長得不一樣（Windows/macOS/Android 三種字型），且動詞／抽象字表達弱。
換成 Twemoji 後風格固定、可跨平台一致，而且 SVG 是**純文字**（git 可 diff、不會像 PNG 每換一版就多存一份 blob）。

**交付**

| 檔案 | 內容 |
|---|---|
| `scripts/fetch_images.py` | emoji → Twemoji 檔名 → 下載 → 驗證 → 改寫 xlsx；`--dry-run/--ids/--force/--check` |
| `scripts/twemoji_map.json` | emoji → 檔名對照（快取＋稽核用，278 筆） |
| `public/images/*.svg` | **295 檔 / 433.4 KB / 平均 1,504 B** |
| `src/ui/WordImage.tsx` | img 改用 `h-[1em] w-[1em]`，沿用呼叫端的字級類別 |
| `src/views/HomeView.tsx` | 頁尾加 Twemoji CC BY 4.0 標註（授權要求） |
| `scripts/build_data.py` | 新增 `MIN_IMAGE_BYTES = 150` 驗證（0 byte／半截檔會變空白圖，比缺檔更難查） |

**實測數據**

- 295/295 全部轉換成功、0 失敗；`--check` 全綠（無孤兒檔、無壞檔）
- 實際站台（localhost preview，動物主題）：`1em` = **60×60 px**、卡片高 221 px 不變、無橫向溢出
- **lazy loading 有效**：33 張卡只請求 **7 張圖、合計 8.3 KB**（其餘在視窗外）
- 全部資源：js 76.6 KB(gzip)＋css 4.3 KB＋images 8.3 KB，**沒有 audio 請求**（點了才抓）
- 測試：pytest **126**（新增 fetch_images 8 個＋build_data 3 個）、vitest 44、typecheck 0

**踩到的坑**

| 坑 | 真相 |
|---|---|
| Twemoji 檔名規則不一致 | 單體去 VS16（`✌️→270c`），**ZWJ 序列保留**（`👨‍⚕️→1f468-200d-2695-fe0f`）；先探測 16 個難例才寫規則 |
| 跨主題共用 emoji | 🦷/🪑/✍️ 三組共用，先落 `.tmp` 再 rename 會讓第二個字找不到檔 → 改成抓一次 bytes 逐字寫 |
| `<img>` 尺寸 | 呼叫端傳 `text-6xl` 是**字級**，對 img 無效；Twemoji SVG 無 width/height → 會用預設尺寸撐破卡片。改 `1em` 後與 emoji 完全等價 |
| 契約限制路徑 | `image_value` 必須符合 `^images/[a-z0-9_-]+\.(webp|png|svg)$` → 不能放子目錄，檔名用 `{id}.svg` |
| 測試 fixture 太小 | 我寫的假 SVG 只有 ~90 B，被新的 150 B 門檻擋下 —— 測試紅燈是**對的**，改 fixture 而不是改門檻 |

---

## Task 16：IPA 音標 + 字級放大

**IPA 來源決策**：ECDICT 的 `phonetic` 實測不可用（西里爾 `ә`、`owl=aul`）→ 改用 **CMUdict**（BSD-2, 126,052 字型）
自建 ARPAbet→IPA。覆蓋率：296 列（含 32 個片語）**零缺字**。

**交付**：`scripts/fetch_ipa.py`（`npm run ipa`，支援 `--force/--ids/--dry-run`）、`tests/test_fetch_ipa.py`（36 個測試）。

**log 抓到的真 bug（第一版寫錯）**

```
[Ipa][PLAN] {"id": "banana", "ipa": "/bənænə/"}          ← 重音不見了
[Ipa][PLAN] {"id": "computer", "ipa": "/kəmpjutɚ/"}      ← 重音不見、且位置算錯
```

原因：`syllable_starts()` 只回傳母音索引，程式在「音節起點 == 母音」時才標重音，
所以**所有以子音開頭的音節都漏標**。修成回傳 `(音節起點, 母音索引)` 兩者後：

```
banana → /bəˈnænə/    computer → /kəmˈpjuːtɚ/    watermelon → /ˈwɔtɚˌmɛlən/ → /ˈwɔːtɚˌmɛlən/
```

**第二輪修正**：單音節不標重音（`school /skuːl/` 而非 `/ˈskuːl/`）、長音補 `ː`、複合字第二個 1 級降次重音。

**字級放大（使用者要求）**

| 位置 | 原 | 後 | 量測 |
|---|---|---|---|
| 列表卡 IPA | `text-xs` (12px) `slate-400` | `text-lg` (18px) `slate-600` | 實測 `ipaFont: 18px` |
| 列表卡中文釋義 | `text-lg` | `text-xl` | — |
| 例句英文／中文 | `text-base` / `text-sm` | `text-lg` / `text-base` | — |
| 卡片模式 IPA | `text-xs` | `text-lg` + `break-words` | 長片語 `/meɪ aɪ ɡoʊ tuː ðə ˈtɔɪlət/` 換 2 行不溢出 |
| 主題卡中文／英文 | `text-lg` / `text-sm` | `text-xl` / `text-base` | 卡高 156 px |

**版面驗證（CDP 模擬 + 量測，不是目視）**：390×844、390×640、1440×700 三種視窗，
卡片模式逐張掃 30 張：`clipY = 0`、`clipX = 0`、`offscreen = 0`（按鈕沒有一顆掉出視窗）。

---

## Task 17：主題卡換圖（契約 v2）+ note 進 UI

**契約 v2**（`schemaVersion` 1 → 2，前後端一起改，build 會擋版本不符）

| 變更 | 內容 |
|---|---|
| `topics.image`（新增，可選） | `images/topic_{id}.svg`；空值＝退回用 emoji。schema pattern 不允許子目錄，所以靠 `topic_` 前綴區隔 |
| `words.note` 進 payload | 原本只存在 xlsx，前端看不到；現在有值才輸出、沒有給 `null` |
| 前端型別 | `Topic.image: WordImage`（與 `Word.image` 共用 discriminated union）、`Word.note: string \| null` |
| build 驗證 | 主題圖也驗「存在 + 大小 ≥ 150 B」，與單字圖同一條規則 |

**主題圖**：16 個主題全部換成 Twemoji（`--topics` 模式），`fetch_images.py --check`
顯示 312 檔 / 459.9 KB（296 單字 + 16 主題，平均 1,509 B）。

**note 顯示**：新增 `WordNote` 元件（`<details>` 收合，標題「ℹ️ 家長參考」），
列表卡與卡片模式都有。內容按「；」拆成清單。

**兩個設計判斷**

1. 過濾開發用資訊：`圖：Twemoji 1f43b` 是追溯用的 codepoint、`自動草稿：規則判定無疑義`
   等於沒說 → 兩者都濾掉。實測 296 字裡 **114 個**仍有教學意義的註記（義項來源、
   取第幾種讀音、台灣用語改寫），**182 個**過濾後為空就不顯示。
2. `WordNote` 必須**先過濾再判斷空**：第一版在過濾前 `if (!note) return null`，
   結果 34 張卡全部長出一個空的「ℹ️ 家長參考」（點開什麼都沒有）。改成
   `lines.length === 0 → return null` 後只剩 7 張該有的（動物主題）。

**量測**：390×844 下主題圖 36×36 px（`text-4xl` × `1em`）、16/16 載入、0 破圖；
whale 展開註記後卡高 324 px、`scrollWidth == clientWidth`（無溢出）；bear 無註記時
不渲染 details。

**追修（同日）**

| 問題 | 證據 | 處理 |
|---|---|---|
| 2 個主題圖有 Twitter 藍底方塊 | 掃 16 個 SVG，只有 `family`(👨‍👩‍👧)、`numbers`(🔢) 帶 `d="M36 32c0 2.209…"` 全幅底色路徑 | 換成透明底：family → 🏠（935 B）、numbers → 🎲（2,662 B）；`🔟`/`👪`/`🧮` 也都驗過（`🔟` 同樣有底色、`👪` 與原檔同一個藍底設計） |
| manifest 的 `images` 只數單字圖 | `--check` 說 312 檔、manifest 說 296 | 改成 `{emoji, file, topic}` 分開數：`{emoji:0, file:296, topic:16}`，加測試 `test_manifest_counts_topic_images_separately` |

選 🎲 而不是 🧮/💯 的理由：🧮 已是 school 主題 `calculator` 的圖（同圖不同概念）、
💯 已是 numbers 主題 `hundred` 的圖（同主題內重複），🎲 全站唯一且點數本身就是數字。

---

## Task 18：測驗畫面（圖片放大 + 答對顯示音標）

**使用者原話**：「圖示佔用了太多的空白」「答對時也要顯示音標」。

**量到的根因**（不是猜的）：選項格 `flex-1` 撐到 175×306，但圖片是 `text-4xl`＝36px 定尺寸
→ **圖只佔格子 3.6% 面積**；desktop 同理（60px / 284×334 = 3.8%）。

| 視窗 | 格子 | 圖片（前） | 圖片（後） | 佔比前→後 |
|---|---|---|---|---|
| 390×844 | 175×268 | 36×36 | 159×252 | 3.6% → **85%** |
| 390×640 | 175×166 | 36×36 | 159×150 | — → 79% |
| 1440×700 | 284×196 | 60×60 | 268×180 | 3.8% → 87% |

**做法**：`WordImage` 新增 `fit` prop（`em` 預設 / `fill` 撐滿父容器）。測驗選項外層給
`flex-1 min-h-0`，圖片 `h-full w-full object-contain` —— 一個 prop 解決「圖跟不上格子」。

**答對顯示音標**：三版迭代才定案：

| 版本 | 問題（都是量測抓到） |
|---|---|
| 文字塞進格子（固定 `h-12`） | 長片語音標折兩行 → `labelClipY=9`、音標底部超出格子（`ipaInsideTile:false`） |
| 改 `min-h-12` | 不裁切了，但那格圖被壓成 180px、其他格 218px → 四格不一致 |
| **文字移到回饋列（定案）** | 四格圖永遠同尺寸（`imgHeights` 只有一個值）、空間是整列寬；正確格改用角落 ✓ 徽章（absolute，不佔版面，也讓狀態不只靠顏色） |

回饋列現在顯示 `單字 / 音標 / 中文`，答對答錯都顯示（答錯時上面多一行「正確答案是：」）。

**驗證**：三種視窗、真實點擊作答、`gridClipY=0`、`tileClipY=0`、`offscreen=0`、
`pageScroll == innerHeight`（單屏）；vision 逐項核對四圖等大、徽章、文字齊全、無裁切。

**追修（同日，使用者驗收後）**

| 項目 | 處理 |
|---|---|
| 三個問句的單字沒有 `?`（`How are you` / `Any questions` / `May I go to the toilet`） | schema 的 word pattern 從 `^[A-Za-z][A-Za-z '\-]*$` 放寬成允許 `?`；改 3 列資料（id 不變）並 `gen_audio --force` 重生 8 檔（含慢速）——問號會改變語調，不能只改字串。加測試 `test_question_mark_is_allowed_in_word` |
| 「ℹ️ 家長參考」→「ℹ️ 其他參考」 | `WordNote` 標題文字 |
| 「聽一次」搬到「下一題」同一列、都放在圖片下方 | 移除頂部按鈕、底部改成 `grid-cols-2`；未作答時「下一題」用 `invisible`（保留寬度，作答時按鈕不位移，也不給小孩看到不能按的灰鈕） |

**量測（三種視窗，作答前後各一次）**：兩顆按鈕 `sameRow: true`、`equalWidth: true`（175/175、284/284）、
`belowImages: true`；作答前後 `grid` 的 y/height **完全相同**（76/608、76/404、76/464）→ 沒有版面位移；
圖片因為讓出頂部按鈕的空間又更大（390×844：252 → **284px**）。

**回饋區高度（第二次量測才定案）**：本機量到「作答前後 grid 高度相同」，但**線上**掉了 20px。
原因：最長答案（`May I go to the toilet?` 的單字＋音標＋中文折 2 行）需要 **85px**，
而當時只保留 64px（`min-h-16`）—— 剛好那台量到的題目答案較短，所以本機看起來沒位移。
改成 `min-h-[5.5rem]`（88px）後三種視窗（含最長片語）移位 **0px**；用 `min-h` 不是 `h`，
未來更長的內容會自己長高而不是被切。圖片代價：390×844 由 284 → 272px。