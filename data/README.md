# data/ — 內容的唯一真相（用 Excel 編輯）

這個目錄是**人手編輯**的原始資料。網站讀的是 `public/data/*.json`（生成物），不要直接改那三份 JSON。

```
data/words.xlsx   ← 單字表（主要工作檔，用 Excel 開）
data/topics.xlsx  ← 主題表（8 個，通常不用動）
data/schema.json  ← 欄位契約（改欄位要同步改 schemaVersion 與前端 types.ts）
```

> **為什麼是 xlsx 而不是 CSV**：CSV 在中文 Windows 上用 Excel 直接開會變亂碼（Excel 用 Big5 解讀 UTF-8）。
> xlsx 沒有編碼問題、雙擊就能改。`build_data.py` 兩種都支援，但**同名時 xlsx 優先**。

## 新增單字（3 步）

1. 用 Excel 開 `data/words.xlsx`，在最下面加一列（欄位見下）。
2. 存檔（維持 .xlsx），執行 `npm run data`。
3. 打開網站，該字會出現在對應主題裡。

**不要做的事**

- 不要手動編輯 `public/data/*.json`（會被覆寫）。
- `id` 不要用大寫、空白或中文（它同時是音檔檔名 `{id}.mp3`）。
- 儲存格前後不要有空白（驗證器會擋）。
- 不要在資料中間留空白列（會被跳過，但列號會對不上，出錯時難找）。

## 欄位

| 欄位 | 必填 | 說明 | 例 |
|---|---|---|---|
| `id` | ✅ | 小寫英數與 `_`/`-`，全表唯一，也是音檔名 | `ice_cream` |
| `word` | ✅ | 實際要唸的英文，可含空白與 `-`、`'` | `ice cream` |
| `pos` | ✅ | `noun`/`verb`/`adj`/`adv`/`pron`/`prep`/`num`/`phrase` | `noun` |
| `zh` | ✅ | 繁體中文釋義，**給小孩看的，要口語** | `冰淇淋` |
| `topic` | ✅ | 必須存在於 `topics.xlsx` | `food` |
| `level` | ✅ | `1`=中年級入門　`2`=中年級進階　`3`=高年級 | `1` |
| `image_type` | ✅ | `emoji` 或 `file` | `emoji` |
| `image_value` | ✅ | emoji 本體，或 `images/xxx.webp`（**相對路徑、不帶開頭斜線**） | `🍦` |
| `example_en` | ⭕ | 例句，**≤ 8 個單字**（硬檢查） | `I like ice cream.` |
| `example_zh` | ⭕ | 例句中文 | `我喜歡冰淇淋。` |
| `ipa` | ⭕ | 含斜線的 IPA，給家長參考（前端不顯示） | `/ˌaɪs ˈkriːm/` |
| `note` | ⭕ | 編輯備註（不會顯示給小孩） | `emoji 與 mother 相近` |

## 三條「軟規則」（程式不強制，但請遵守）

1. **同一主題內 emoji 不要重複** —— 聽音選圖會出現兩張一樣的圖，題目就無解。
   同理**不要有兩個同 `word` 的詞條**（`orange` 橘子 vs `orange` 橘色 → 發音相同、兩張圖都對）。
2. **例句盡量只用已收錄的字**，讓小孩不會撞到沒學過的字。
3. **中文釋義不用機翻**：寫口語一點（`狗會跑` 而不是 `狗能夠奔跑`）。教錯比不教更糟。

## 中文釋義怎麼來的（重要）

- 108 課綱字表**本身沒有中譯**（純英文、按字母排序）。
- LTTC GEPT Kids 字表有中譯，但**著作權屬 LTTC，不能抄**。
- 本專案用 MIT 授權的 **ECDICT** 當草稿來源，再由人挑「小孩該學的義項」。
  實測：ECDICT 首義常不是兒童義（`ruler` → 統治者、`bag` → 袋子、`drink` → 飲料），
  音標也不是標準 IPA（用西里爾字母 `ә`），所以新字的 `ipa` 一律留空。

## 為什麼圖片 Phase 1 全用 emoji

統一風格比「每張圖都精緻」更重要：小孩靠形狀辨識，混用照片與插畫會讓他分心去猜「這張圖在畫什麼」。
動詞與形容詞 emoji 表達弱，留到 Phase 2 用 `image_type=file` 補圖（只改 xlsx，不動程式）。

## 改了資料之後

```bash
npm run data     # 1) 驗證＋產生 public/data/*.json  2) 生成缺的音檔  3) 刷新 manifest
git add -A && git commit -m "feat(data): add N words" && git push
```

CI 會重跑 `build_data.py` 並檢查 `public/data` 是否與來源同步；忘記跑 `npm run data` 會直接紅燈。
