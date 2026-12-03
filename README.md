# 英文單字圖卡（Kids English Flashcards）

給國小中年級小孩用的英文單字圖卡：**看圖 → 點一下就唸給你聽**，附聽音選圖小測驗。
純靜態網站（無後端），發音音檔是預先生成好的 MP3，所以**每個裝置聽到的發音完全一樣、沒網路也能用**。

## 線上網址

**https://expetree3192.github.io/english-kids/** — 已部署，手機可直接開（HTTPS、不需同網段）。

- repo：`expetree3192/english-kids`（public），push 到 `main` 由 GitHub Actions 自動部署。
- `vite.config.ts` 的 `base` 必須等於 `/<repo名>/`；改 repo 名就要同步改這裡並重驗。
- 驗證紀錄：HTML 634B、JS 235129B、CSS 14089B、`words.json` 4175B、`cat.mp3` 5228B 全部 200；缺檔正確回 404（本機 `vite preview` 會用 index.html 回 200，別被騙）。

## 本機開發

```bash
npm install
npm run dev            # http://localhost:5173/english-kids/
npm run dev -- --host  # 手機同 WiFi 連 http://<PC-IP>:5173/english-kids/
```

> 手機連不上通常是 Windows 防火牆擋 inbound。用管理員 PowerShell 開一次：
> ```powershell
> New-NetFirewallRule -DisplayName "Vite dev 5173 (LAN only)" -Direction Inbound -Protocol TCP -LocalPort 5173 -RemoteAddress 192.168.124.0/24 -Action Allow
> ```

## 資料流程（改了內容要做什麼）

```
data/words.csv  ──┐
data/topics.csv ──┼─→ scripts/build_data.py ─→ public/data/*.json
data/schema.json ─┘                                   │
                                                      └─→ scripts/gen_audio.py ─→ public/audio/words/*.mp3
```

```bash
npm run data     # 等同：build_data.py → gen_audio.py → build_data.py（刷新 manifest）
```

- 新增單字：在 `data/words.csv` 加一列，跑 `npm run data`，commit（含新 mp3）。欄位說明見 `data/README.md`。
- 音檔已存在且合格就跳過，不會重打 TTS；`--force` 才重生。
- 音檔參數（`en-US-JennyNeural`、去頭尾靜音、`loudnorm`）見 `scripts/gen_audio.py` 與 skill `tts-audio-assets`。

## 檢查

```bash
npm run typecheck     # tsc --noEmit
npm test              # vitest（核心邏輯）
npm run build         # tsc + vite build → dist/
./.venv/Scripts/python.exe -m pytest   # 資料管線（build_data / gen_audio）
```

## 架構

```
src/
├─ obs/        觀測層：唯一碰 console/window 的 logger（[Area][TAG] 格式、window.__kidsDiag()）
├─ core/       純邏輯：型別、洗牌/出題/進度（不 import React、不碰 DOM）
├─ services/   外部邊界：資料載入（唯一 fetch 出口）、音訊播放（可替換 provider）
├─ ui/         呈現元件（WordImage 是唯一懂 emoji/file 兩種來源的地方）
└─ views/      畫面組合（Home / Topic / CardDeck / Quiz）
```

依賴方向：`ui → views → App → services → core`，任何層都可 import `obs`，`obs` 不 import 業務模組。
資產路徑一律**相對**、由 `services` 拼 `import.meta.env.BASE_URL` —— GitHub Pages 子路徑才不會 404。

## 授權與來源

單字難度對齊教育部 108 課綱國小階段字彙量與國小英語科基本學習內容；圖片 Phase 1 使用 emoji。