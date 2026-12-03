# 生產工具（全部離線，不呼叫任何 LLM）

加字不再需要花 token。流程固定三步，工具會做掉查字典、挑義項、選圖、產例句、驗證、出音檔。

## 最常用：加一批新字

```bash
# 1. 先看它打算怎麼寫（不寫檔）
npm run add -- --topic animals --words kangaroo,crocodile,owl,whale,rooster --dry-run

# 2. 確定後寫入 + 產生音檔 + 重建 JSON（一次到位）
npm run add -- --topic animals --words kangaroo,crocodile,owl,whale,rooster --audio

# 3. 看結果
npm run verify          # tsc + vitest + pytest
npm run build && git add -A && git commit -m "feat(data): add 5 animals" && git push
```

字多時用檔案（一行一個，`#` 後面是註解）：

```bash
npm run add -- --topic food --file new_words.txt --audio
```

## 加片語（字典與規則幫不上忙時）

片語常常沒有對應的 emoji、字典釋義也不對，所以有一條「手動輸入」的路徑：

```bash
# phrases.tsv（Tab 分隔；# 開頭是註解，第一列可以是表頭）
# word          zh        emoji  example_en              example_zh
good morning    早安      🌞     Good morning!           早安！
thank you       謝謝      🙏     Thank you very much.    非常謝謝你。

npm run add -- --topic time --manual-file phrases.tsv --audio
```

規則：`pos` 自動設為 `phrase`（含空白時）；**片語不套例句樣板**（否則會生出
`It is good morning.` 這種錯句子），沒給例句就留空，卡片就不顯示例句。

## 改錯字／改大小寫（就地更新，不必開 Excel）

```bash
# 改 TSV 內容後，加 --update 就是「同 id 換掉」
npm run add -- --topic greetings --manual-file data/inbox/greetings.tsv --update
```

- 同 id → **原地取代**，卡片順序不會跳掉（`merge_rows` 保證）
- 沒加 `--update` 而 id 已存在 → 會被當成衝突擋下，並提示可以加 `--update`
- 衝突檢查會**排除**要更新的那幾列，但仍會抓「撞到別人的 emoji／單字」

## 工具清單

| 指令 | 腳本 | 做什麼 |
|---|---|---|
| `npm run add` | `add_words.py` | 英文 → 完整一列（id/詞性/釋義/難度/emoji/例句）；也能建主題（`--create-topic`）與匯入片語（`--manual-file`） |
| `npm run dict` | `ecdict.py` | 查 ECDICT：音標、詞頻、所有義項（判斷義項時用） |
| `npm run data` | `build_data.py` | xlsx → `public/data/*.json`（含契約與跨列驗證） |
| `npm run audio` | `gen_audio.py` | 產生 MP3（正常 + 慢速）；`--ids` 只處理指定字 |
| `npm run review` | `review_senses.py` | 產出「字典首義 vs 目前釋義」複查 xlsx 給家長 |
| `npm run check-audio` | `verify_audio.py` (94) | 音檔長度／峰值／慢速比／缺檔抽驗 |
| `npm run images` | `fetch_images.py` | emoji → **Twemoji SVG** 下載並改寫 xlsx（`image_type=file`） |
| `npm run check-images` | `fetch_images.py --check` | 驗證 SVG 內容與引用（孤兒檔、0 byte、非 SVG） |
| `npm run ipa` | `fetch_ipa.py` | CMUdict → IPA 音標（含輕重音），寫進 `ipa` 欄 |

## `add_words.py` 的規則（也是它的極限）

1. **只支援已存在的主題**。要開新主題先手動加一列到 `data/topics.xlsx`。
2. **義項**：先用詞性過濾，再用主題關鍵字（`TOPIC_HINTS`）挑，同分取詞典順序前面。
   - 只有一個義項 → 直接採用（信心 high）
   - 有主題關鍵字命中且唯一 → high
   - 其餘 → medium，會列在「⚠ 需要人看一眼」
   - 出現「俚語／比喻／領域標記」的義項會被排除
3. **emoji**：查 `scripts/emoji_map.json`（現有 368 筆）。查不到就**跳過該字**，不會亂塞。
   要加新字就先補這張表，或用 `--emoji 🦊` 指定。
4. **例句**：依主題樣板產生（≤ 8 字）。冠詞 a/an 用 ECDICT 音標判定，所以 `an owl`、`a pizza`、`an hour` 都對。
5. **難度**：ECDICT 中考標籤／牛津三千／詞頻 + 字長 → level 1–3。
6. **衝突**：id 重複、單字已存在、同主題 emoji 重複、簡體字、例句過長 → 直接拒寫。
7. 每一列 `note` 欄都寫「自動草稿：…」，人改過就把 note 改掉，方便日後分辨。

## 換圖：emoji → Twemoji SVG

```bash
npm run images            # 預設只轉還是 emoji 的列（已轉的會跳過）
npm run images -- --ids dog,cat --force    # 指定字重抓
npm run images -- --topics                 # 主題卡圖（topics.xlsx → images/topic_{id}.svg）
npm run check-images      # 驗證 SVG 本體與引用（含主題圖、孤兒檔）
npm run data              # 重建 JSON（build 也會驗檔案大小）
```

主題圖檔名固定加 `topic_` 前綴：契約的 `image_value` 不允許子目錄
（`^images/[a-z0-9_-]+\.(svg|png|webp)$`），靠前綴跟單字圖區隔；`topics.xlsx`
的 `image` 欄留空就退回用 `emoji` 顯示。

規則與坑（都實測）：

- **檔名轉換**：單體 emoji 去 VS16（`✌️ → 270c`、`❤️ → 2764`），但 **ZWJ 序列要保留**
  （`👨‍⚕️ → 1f468-200d-2695-fe0f`）。腳本會依序試「去 VS16」「保留」兩種，取第一個 200。
- **跨主題共用 emoji**（🦷 tooth/dentist、🪑 chair/sit、✍️ write/writer）：抓一次 bytes 再逐字寫檔，
  不要先落 `.tmp` 再 rename —— 第二個字會找不到暫存檔（實測會炸）。
- **`image_value` 路徑格式受契約限制**：`^images/[a-z0-9_-]+\.(webp|png|svg)$`，所以檔案放
  `public/images/{id}.svg`，**不能**有子目錄。
- **前端尺寸**：`<WordImage>` 給 img 的是 `h-[1em] w-[1em]`。Twemoji SVG 只有 viewBox、
  沒有 width/height，若照原本傳 `text-6xl`（字級類別）給 img，瀏覽器會用預設尺寸把卡片撐破。
- **授權**：Twemoji 是 CC BY 4.0，頁尾必須標註（`HomeView` 的 footer 已放）。
- **改回 emoji**：把該列 `image_type` 改 `emoji`、`image_value` 填回 emoji 即可，前端兩種都支援。

## 音標：CMUdict → IPA（含重音）

```bash
npm run ipa                 # 只填空的
npm run ipa -- --force      # 全部重算（換慣例時用）
npm run ipa -- --ids dog,computer --dry-run
```

**為什麼不用 ECDICT 的 `phonetic`**：實測它拿西里爾 `ә` 冒充 `ə`、`owl` 寫成 `aul`（不是 `aʊl`），
那是錯的資料 —— 寧可空著也不要教錯。CMUdict（BSD-2，126k 字）是唯一「可散布 + 有重音 + 覆蓋足夠」的來源，
代價是要自己做 ARPAbet→IPA。

**慣例（與 Cambridge／Oxford 美式一致）**

| 規則 | 例子 |
|---|---|
| 長音標 `ː` | `iː / uː / ɑː / ɔː / ɝː` → `three /θriː/`、`school /skuːl/` |
| `AH0` → `ə`、`AH1` → `ʌ` | `banana /bəˈnænə/` |
| `ER0` → `ɚ`、`ER1` → `ɝː` | `mother /ˈmʌðɚ/`、`bird /bɝːd/` |
| **單音節不標重音** | `dog /dɔːɡ/`（不是 `/ˈdɔːɡ/`） |
| 重音標在**音節開頭的子音前** | `computer /kəmˈpjuːtɚ/`（不是 `kəmpˈjuːtɚ`） |
| 複合字第二個 1 級降成次重音 | `watermelon /ˈwɔːtɚˌmɛlən/` |
| 片語逐字轉、以空白相接 | `fire truck /ˈfaɪɚ trʌk/` |

**坑（都實測踩過）**

- **重音位置不能只看母音索引**：第一版把重音標在「母音」前面，`banana` 變 `/bənænə/`（重音整個消失）。
  要記「音節起點」與「該音節母音」兩個索引，標在起點。
- 音節首要用合法子音群表判斷（`computer` 的 `M P Y` → `M` 屬前音節、`PY` 才是後音節開頭）。
- CMUdict 是**美式**、無詞性、無釋義；`AH0`/`AH1` 必須分開對應，否則所有非重音音節都變 `ʌ`。
- 一個字多種讀音（`hello×2`）只取第一種，並寫進 `note` 留痕。
- `ipa` 欄有 schema 的 `maxLength: 60`，長片語會撞到 → 腳本先驗長度，超長就報錯不寫。

## 已知的坑（都實測過）

- **ECDICT 的 `translation` 用字面 `\n` 分隔**，不是真換行；直接 splitlines 會拿到一整行。
- **音標格式不統一**：`owl = aul`（不是 `aʊl`）、`pizza = 'pi:tsə`（前面有重音符）。
  所以 a/an 判定要「跳到第一個字母」再比對子音音素，列母音清單一定漏。
- **字典首義對小學生常常不能用**：`ruler` 統治者、`bag` 袋子、`drink` 飲料。
  這就是 `npm run review` 存在的理由，別跳過。
- **`gen_audio.py` 預設只檢查檔案大小**（快了 500 倍）。要修壞檔得 `--verify-existing`；
  新加字請用 `--ids`，只處理那幾個字（20 個 job，約 1 分鐘）。
- **同字不得兩義**：`orange` 只能出現在一個主題（發音相同會讓聽音選圖無解）。build 會擋。

## 加新主題（一行指令，不必開 Excel）

```bash
npm run add -- --topic classroom \
  --create-topic "classroom,Classroom English,教室用語,🏫,16" \
  --manual-file data/inbox/classroom.tsv --audio
```

`--create-topic` 格式是 **`id,name_en,name_zh,emoji,order`**，五欄都要寫。
**id 必須明寫**：先前用 `name_en` 推導，`Classroom English` 推出 `classroom_english`，
跟 `--topic classroom` 不一致就直接失敗。

自動判斷（`TOPIC_HINTS` / `TEMPLATES`）只適用「字典查得到的單字」；
片語主題走 `--manual-file`，不需要另外註冊。

現成的片語語料放在 `data/inbox/`（`greetings.tsv` 17 句、`classroom.tsv` 18 句），
改完直接重跑上面那行就會 upsert 進 xlsx。