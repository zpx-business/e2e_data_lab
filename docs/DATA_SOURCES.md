# 資料來源、蒐集與清洗

本專案需要三類資料：縣市工業用電量、台電電價級距、月度氣候。三個 collector 都已提供，透過 `ingest/run_all.py` 執行；來源失敗時可回退 `data/seed/`，也可用 `--no-fallback` 強制報錯。目前用電是真實快照、氣候優先載入 `data/seed/weather_summary.csv`（2023–2026 月彙整，缺檔才回退示範樣本 `cwa_weather.csv`），電價級距則仍是簡化示範資料。

## 三個來源

| 來源 | 目標資料 | 擷取方式 | 寫入欄位 | 目前狀態 |
|---|---|---|---|---|
| data.gov.tw 資料集 29935 | 桃園市、臺中市、高雄市 2023 至 2026 年的工業部門月度用電量 | 下載台電資源檔 CSV；`ingest/taipower_usage.py` | `energy_usage.city_id`、`year`、`month`、`sector`、`usage_kwh`、`source` | 真實快照，135 筆，2023-01 至 2026-09 |
| taipower.com.tw 電價公告 | 電價版本、生效日、夏月與非夏月費率、用戶類別、級距上下界 | `TAIPOWER_RATE_TABLE` 指定的 CSV 覆寫，或對公開頁面做最佳努力 HTML 解析；`ingest/taipower_rates.py` | `tariff_versions.*`、`tariff_tiers.*` | 示範級距，2 版 20 筆 |
| `weather_summary.csv` / opendata.cwa.gov.tw | 三城市月度平均氣溫與雨量 | 本機 `load_seed.py` 優先載入 `weather_summary.csv`；線上為 REST API `O-A0001-001`（`ingest/cwa_weather.py`） | `weather_monthly.city_id`、`year`、`month`、`avg_temp_c`、`rainfall_mm`、`source` | 月氣象彙整 144 筆（原始 6 城 288 筆）；無金鑰時 collector 回退 `cwa_weather.csv` |

### 用電資料

collector 的預設資源檔是：

```text
https://service.taipower.com.tw/data/opendata/apply/file/d007012/001.csv
```

可用 `TAIPOWER_USAGE_URL` 指向其他資源。來源欄位包含 `年月`、`縣市`、`用電性質`、`售電量(度)`、`用電佔比(%)`。處理規則如下：

- 只保留 `用電性質` 包含「工業」的列。這是硬性條件，住宅、服務業與農林漁牧都不寫入。
- `年月` 是民國年加月份，例如 `11509` 代表民國 115 年 9 月，collector 轉成 2026-09。也接受 `202609`、`115-09` 與拆分欄位。
- 售電量可能含千分位逗號與空白，先移除再轉浮點。
- 城市以 `domain.normalize_city()` 正規化，只保留三個專題城市。
- 年度必須在 2023 至 2026，月份必須在 1 至 12。
- 用電量必須大於 0 且不大於 `1_000_000_000_000` kWh，避免解析錯誤的荒謬值。
- 同一城市、年月、部門只保留第一筆，避免來源重複列。
- `source` 寫入 `data.gov.tw 29935 台電各縣市用電統計（工業）`。

目前快照只到 2026-09，因為台電開放資料尚未提供之後的月份。`data/seed/taipower_usage.csv` 就是這份真實快照；`scripts/generate_seed.py` 預設不會覆寫它，只有 `--force` 才會改回合成資料。

### 電價資料

`ingest/taipower_rates.py` 有兩條 supply path：

1. CSV 覆寫：`TAIPOWER_RATE_TABLE` 指向一個目錄，內含 `tariff_versions.csv` 與 `tariff_tiers.csv`。預設值是 `data/seed/`，所以預設執行會直接載入種子 CSV，狀態為 `success`。
2. HTML 最佳努力解析：若 CSV 覆寫不可用，抓取 `https://www.taipower.com.tw/`，尋找含「級距」、「度數」、「售電度數」、「用電量」或 `kwh` 的表格。台電頁面改版時可能失效，失敗就回退種子。

載入前會驗證：

- 每個 `(version, season, customer_type)` 的級距從 1 開始連續。
- `min_kwh` 必須接上前一級的 `max_kwh`。
- 費率必須大於 0。
- `season` 必須是 `summer` 或 `non_summer`。
- `customer_type` 不可空白，預設 `工業低壓`。

目前種子的兩個版本 `2023-04-01`、`2024-10-16` 與五級費率是簡化示範，不是台電正式公告值。HTML 解析會把抓取當天日期當成版本識別字，因此每次成功解析都可能產生新版本；正式使用前應確認版本與生效日，不能直接把抓取日當成公告生效日。

### 氣候資料

collector 使用中央氣象署 `O-A0001-001`（氣象觀測站全測站逐時氣象資料），網址為 `{CWA_BASE_URL}/datastore/O-A0001-001`。城市與測站對應如下，測站代碼可能變動，連線前應再核對：

| 城市 | 測站代碼 | 測站 |
|---|---|---|
| 桃園市 | 467050 | 新屋 |
| 臺中市 | 467490 | 臺中 |
| 高雄市 | 467441 | 高雄 |

處理方式：

- 以 `stationName`、`CountyName` 或測站代碼對到三個城市。
- 解析 `weatherElement` 的 `AirTemperature` 與 `Precipitation`，缺值 `-99`、`-98`、`X`、`T` 與空字串都視為沒有值。
- 依城市與年月分桶，氣溫取算術平均，雨量也取算術平均。
- `rainfall_mm` 目前是逐時降水觀測的平均值，不是月累積雨量。解讀圖表時不能把它當成月總雨量。
- 沒有氣溫的月份不寫入；雨量可以缺，存 NULL。

重要限制：`CWA_API_KEY` 現在會以 `Authorization` 查詢參數放進請求。本環境沒有金鑰，氣候仍使用示範種子；設定金鑰後執行 `python -m ingest.run_all --source weather` 才會嘗試換成真實觀測。測站代碼與資料格式仍需在第一次連線時核對，失敗時會回退並在 `ingestion_runs` 記錄原因。

## 執行方式

```bash
# 三個 collector 都跑；失敗時回退種子
python -m ingest.run_all --source all

# 只跑單一來源
python -m ingest.run_all --source usage
python -m ingest.run_all --source rates
python -m ingest.run_all --source weather

# 來源失敗時直接報錯，不接受回退
python -m ingest.run_all --source usage --no-fallback
```

`run_all.py` 會先 `Base.metadata.create_all()`，再逐一建立 session 執行 collector，最後印出來源、狀態與筆數。Makefile 的 `make ingest` 等價於 `python -m ingest.run_all --source all`。

目前一次執行的輸出格式如下：

```text
source           status    rows
taipower_usage   success   135
taipower_rates   success   22
cwa_weather      fallback  135
     message: CWA_API_KEY is empty
```

`rows` 是本次新增或更新的筆數，不是資料表總筆數。用電與氣候以自然鍵 upsert，所以重跑會得到相同筆數；電價版本 upsert、級距刪除重建，回傳的是版本數加級距數。

## 清洗與共通工具

`ingest/common.py` 提供：

- 共用的 `httpx.Client`，逾時由 `REQUEST_TIMEOUT` 控制，預設 20 秒，帶 `User-Agent: dragon-ingest/1.0`，跟隨轉址。
- `fetch_text()` 在 HTTP 錯誤時 `raise_for_status()`。
- `parse_text()` 先去除 UTF-8 BOM；內容以 `{` 或 `[` 開頭時當 JSON，否則當 CSV。JSON 會嘗試 `records`、`data`、`result`、`items` 等常見外層鍵。
- `read_csv()` 與 `write_csv()` 統一使用 UTF-8。
- `log_run()` 建立 `ingestion_runs` 稽核列。

`ingest/load_seed.py` 的載入規則：

1. 城市正規化：`domain.normalize_city()` 接受正式名稱、別名與代碼，並把「台」換成「臺」後比對。`桃園`、`桃園縣` 會對到 `桃園市`；`台中市`、`台中`、`臺中` 會對到 `臺中市`；`高雄`、`高雄縣` 會對到 `高雄市`。
2. 未知城市跳過：`load_usage()` 與 `load_weather()` 若無法辨識城市，會直接跳過該列，不拋出例外。collector 已在清洗階段先過濾，但載入器仍保留寬容行為。
3. 部門預設：CSV 的 `sector` 空白時使用 `工業`。
4. 年月轉整數：`year`、`month` 以整數寫入。載入器本身沒有年度與月份範圍檢查，範圍由 collector 與 API 負責。
5. 數值轉浮點：用電量、氣溫、雨量、費率皆轉為 `float`。空白雨量轉為 NULL；空白級距上界轉為 NULL，代表無上限。
6. 自然鍵 upsert：用電以 `(city_id, year, month, sector)` 比對，氣候以 `(city_id, year, month)` 比對，存在則更新，不存在則新增。
7. 電價版本 upsert：版本以 `version` 主鍵比對；級距在每次載入時先刪除該版本的所有級距，再重新插入。
8. 日期解析：`effective_from` 使用 ISO 日期 `YYYY-MM-DD`，由 `date.fromisoformat()` 解析。
9. 不做的處理：目前沒有離群值統計偵測、單位自動換算、缺月補值或跨來源合併。用電只有 0 與 `MAX_USAGE_KWH` 的上下界防護，不是統計離群偵測。

## 驗證規則

| 層次 | 規則 | 目前狀態 |
|---|---|---|
| 資料庫 | 城市代碼與名稱唯一 | 已由 `cities` 唯一索引保證 |
| 資料庫 | 同城市同年月同部門用電唯一 | 已由 `uq_usage_city_ym_sector` 保證 |
| 資料庫 | 同城市同年月氣候唯一 | 已由 `uq_weather_city_ym` 保證 |
| 資料庫 | 同版本同季節同用戶類別同級距唯一 | 已由 `uq_tier_identity` 保證 |
| collector | 只載入工業列、年度 2023 至 2026、月份 1 至 12 | `taipower_usage.py` 已實作 |
| collector | 級距連續、上下界相接、費率為正 | `taipower_rates.py` 的 `_validate_tiers()` |
| API | `year` 2023 至 2026、`month` 1 至 12 | 已由 Query 與 Pydantic 驗證 |
| API | `monthly_kwh` 大於 0 | 已由 Query 與 Pydantic 驗證 |
| API | 期間格式 `YYYY` 或 `YYYY-MM` | 已由 `trend.parse_period()` 驗證 |
| 服務 | 電費分攤合計等於 `energy_fee` | `scripts/verify_project.py` 與 `tests/test_cost.py` |
| 服務 | 夏月電費高於非夏月 | `scripts/verify_project.py` 與 `tests/test_cost.py` |
| 全庫 | 城市 3、用電至少 135、氣候至少 135、版本至少 2、級距至少 20 | `scripts/verify_project.py` |
| 展示 | Dashboard 至少 5 個 canvas，且有 6 張圖與端點引用 | 已通過，實際 6 張 |
| 文件 | 八份文件存在且大於 500 bytes | 已通過 |

`python scripts/verify_project.py` 會實際查資料庫、呼叫 API、檢查 OpenAPI、Dashboard 檔案與文件。`python -m pytest -q` 目前有 14 個測試，涵蓋健康檢查、城市清單、用電篩選、趨勢、比較、氣候、年度彙總與電費計算。

## 資料血緣與 ingestion_runs

每次 collector 執行會在 `ingestion_runs` 留下：

| 欄位 | 寫入時機 |
|---|---|
| `source` | 開始時填入 `taipower_usage`、`taipower_rates` 或 `cwa_weather` |
| `started_at` | 開始時由預設值寫入 UTC 時間 |
| `finished_at` | 成功、回退或失敗結束時更新 |
| `status` | 開始時 `running`，結束時 `success`、`fallback` 或 `failed` |
| `rows_written` | 結束時填入新增或更新的筆數 |
| `message` | 回退原因、錯誤摘要或備註 |

`log_run()` 在離開 context manager 時會 commit。正常結束若 collector 沒有改狀態，會自動設為 `success`；collector 捕獲來源錯誤並回退時，自行設為 `fallback` 並寫入原因；未處理的例外會設為 `failed`，寫入 `型別: 訊息`，然後重新拋出。

目前資料庫有 5 筆稽核紀錄，包含用電成功、用電網路失敗回退、用電再次成功、電價成功與氣候因缺少金鑰回退。`scripts/init_db.py` 與 `scripts/generate_seed.py` 不會寫入 `ingestion_runs`；只有 collector 會。

## 設定 CWA_API_KEY

1. 到 <https://opendata.cwa.gov.tw/> 註冊並取得 API key。
2. 在專案根目錄建立 `.env`：

```bash
cp .env.example .env
```

3. 編輯 `.env`，填入：

```dotenv
CWA_API_KEY=你的金鑰
CWA_BASE_URL=https://opendata.cwa.gov.tw/api/v1/rest/datastore
REQUEST_TIMEOUT=20
```

4. `app/config.py` 會用 `python-dotenv` 讀取 `.env`，`CWA_API_KEY` 預設為空字串，`CWA_BASE_URL` 已有預設值。
5. `.env` 已被 `.gitignore` 排除，不可提交。若金鑰外洩，應立即到平台更換。
6. 如前述，目前 collector 尚未把金鑰放進請求，設定後仍可能回退。修正前建議用 `--no-fallback` 測試，確認即時路徑是否真的可用。

## 法規、倫理與推論限制

- 公開的縣市工業用電量是區域聚合統計，不能反推個別企業的用電量、契約容量或實際電費。即使某企業位於桃園市，也不能把桃園市的平均值套用到該企業。
- 本系統的電費試算使用假設的 `monthly_kwh` 與簡化級距，結果只能作為情境比較，不是台電帳單。實際電費還包含基本電費、功率因數調整、時間電價、契約容量、燃料成本調整及其他公告項目。
- 用電資料是真實開放資料，但氣候與電價目前是示範資料。圖表與簡報若同時使用兩者，必須在標題、圖例或備註分開標示，不能把整張圖稱為官方統計。
- 使用政府開放資料時應遵守其授權條款與 attribution 要求。資料集識別碼已知為 29935，授權與更新頻率仍應以 data.gov.tw 頁面為準。
- collector 應尊重來源網站的 robots 規範、速率限制與 API 使用條款。目前每個來源一次請求，沒有大量抓取或繞過驗證。
- 氣象資料與用電的相關性不等於因果關係。夏季用電上升可能同時受氣溫、產業景氣、工作日數與設備效率影響，簡報不可只憑相關係數下因果結論。
- 2026 年資料只到 9 月。任何全年比較、月平均或年增率都必須說明期間，不能把 9 個月當成 12 個月。
