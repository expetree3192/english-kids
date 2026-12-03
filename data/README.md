# data/ — 內容的唯一真相

這個目錄是**人手編輯**的原始資料。網站讀的是 `public/data/*.json`（生成物），不要直接改那两份 JSON。

```
data/words.csv   ← 單字表（主要工作檔）
data/topics.csv  ← 主題表（8 個，通常不用動）
data/schema.json ← 欄位契約（改欄位要同步改 schemaVersion 與前端 types.ts）
```

## 新增一個單字（3 步）

1. 在 `words.csv` 最後加一列。欄位說明見下。
2. 跑 `npm run data`（= `scripts/build_data.py` + `gen_audio.py` + `check_assets.py`）。
3. 打開網站，該字會出現在對應主題裡。

**不要做的事**：不要手動編輯 `public/data/*.json`（會被覆寫）；不要在 `id` 用大寫或空格（它同時是音檔檔名）。

## 欄位

| 欄位 | 必填 | 說明 | 例 |
|---|---|---|---|
| `id` | ✅ | 小寫英數與 `_`/`-`，全表唯一，也是音檔名 | `ice_cream` |
| `word` | ✅ | 顯示用的英文，可含空白與 `-`、`'` | `ice cream` |
| `pos` | ✅ | `noun`/`verb`/`adj`/`adv`/`pron`/`prep`/`num`/`phrase` | `noun` |
| `zh` | ✅ | 繁體中文釋義，**必須人工校對** | `冰淇淋` |
| `topic` | ✅ | 必須存在於 `topics.csv` | `food` |
| `level` | ✅ | `1`=中年級入門　`2`=中年級進階　`3`=高年級 | `1` |
| `image_type` | ✅ | `emoji` 或 `file` | `emoji` |
| `image_value` | ✅ | emoji 本體，或 `images/xxx.webp`（相對路徑、不帶開頭斜線） | `🍦` |
| `example_en` | ⭕ | 例句，**≤ 8 個單字**（build 會檢查） | `I like ice cream.` |
| `example_zh` | ⭕ | 例句中文 | `我喜歡冰淇淋。` |
| `ipa` | ⭕ | 含斜線的 IPA，給家長看 | `/ˌaɪs ˈkriːm/` |
| `note` | ⭕ | 編輯備註（不會顯示給小孩） | `動詞 emoji 表達弱` |

## 兩條「軟規則」（供 Task 12 編字時遵守，程式不強制）

1. **例句只用該 level 已收錄的字**：讓小孩讀例句時不會撞到沒學過的字。目前只有 9 個樣板字，這條還做不到，等字庫到 100 字再套用。
2. **中文釋義不用機翻**：寧可寫得口語一點（`狗會跑` 而不是 `狗能夠奔跑`）。教錯比不教更糟。

## 為什麼圖片 Phase 1 全用 emoji

統一風格比「每張圖都精緻」更重要：小孩靠形狀辨識，混用照片與插畫會讓他分心去猜「這張圖在畫什麼」。動詞與形容詞 emoji 表達弱，留到 Phase 2 用 `image_type=file` 補圖（只改 CSV，不動程式）。