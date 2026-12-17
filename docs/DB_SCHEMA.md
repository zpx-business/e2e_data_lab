# 資料庫設計

系統使用六個資料表：`cities`、`energy_usage`、`weather_monthly`、`tariff_versions`、`tariff_tiers`、`ingestion_runs`。預設資料庫是 SQLite 單檔 `data/dragon.db`；將 `DATABASE_URL` 改成 PostgreSQL 後，同一組 SQLAlchemy 模型與查詢可直接運作。

## ER 圖

```mermaid
erDiagram
    cities ||--o{ energy_usage : "city_id"
    cities ||--o{ weather_monthly : "city_id"
    tariff_versions ||--o{ tariff_tiers : "version"

    cities {
        INTEGER id PK
        STRING code UK
        STRING name UK
        STRING region
    }

    energy_usage {
        INTEGER id PK
        INTEGER city_id FK
        INTEGER year
        INTEGER month
        STRING sector
        FLOAT usage_kwh
        STRING source
    }

    weather_monthly {
        INTEGER id PK
        INTEGER city_id FK
        INTEGER year
        INTEGER month
        FLOAT avg_temp_c
        FLOAT rainfall_mm
        STRING source
    }

    tariff_versions {
        STRING version PK
        DATE effective_from
        STRING name
        FLOAT fixed_fee_per_month
        STRING source_url
        TEXT notes
    }

    tariff_tiers {
        INTEGER id PK
        STRING version FK
        STRING season
        STRING customer_type
        INTEGER tier_no
        FLOAT min_kwh
        FLOAT max_kwh
        FLOAT rate_per_kwh
    }

    ingestion_runs {
        INTEGER id PK
        STRING source
        DATETIME started_at
        DATETIME finished_at
        STRING status
        INTEGER rows_written
        TEXT message
    }
```

`ingestion_runs` 是獨立的稽核表，沒有外鍵。這是刻意設計：蒐集工作可能失敗在寫入任何業務資料之前，稽核紀錄仍必須存在，因此不能依賴 `cities` 或 `energy_usage` 的資料列。

SQLAlchemy 在 SQLite 使用 `INTEGER`、`VARCHAR`、`FLOAT`、`DATE`、`DATETIME`、`TEXT` 的型別親和性。PostgreSQL 會使用對應的原生型別。圖中的 `STRING` 代表模型中帶長度限制的 `VARCHAR`。

## 資料表說明

### cities

| 欄位 | 型別 | 可空 | 說明 |
|---|---|---|---|
| `id` | INTEGER | 否 | 主鍵，自動遞增 |
| `code` | VARCHAR(8) | 否 | 城市代碼，`TYN`、`TXG`、`KHH`，唯一 |
| `name` | VARCHAR(16) | 否 | 正式名稱，`桃園市`、`臺中市`、`高雄市`，唯一 |
| `region` | VARCHAR(8) | 否 | 北部、中部、南部 |

`code` 與 `name` 都建立唯一索引。`domain.CITIES` 是種子與 API 的權威清單，`/meta/cities` 直接回傳這份常數，不查資料庫；`load_cities()` 會把資料列補齊或更新名稱與區域，不會刪除額外城市。

### energy_usage

| 欄位 | 型別 | 可空 | 說明 |
|---|---|---|---|
| `id` | INTEGER | 否 | 主鍵 |
| `city_id` | INTEGER | 否 | 外鍵指向 `cities.id` |
| `year` | INTEGER | 否 | 西元年，實務範圍 2023 至 2026 |
| `month` | INTEGER | 否 | 月份 1 至 12 |
| `sector` | VARCHAR(16) | 否 | 部門，預設 `工業` |
| `usage_kwh` | FLOAT | 否 | 該城市該月該部門用電量，單位 kWh |
| `source` | VARCHAR(128) | 否 | 來源標示，預設空字串 |

唯一鍵 `uq_usage_city_ym_sector` 為 `(city_id, year, month, sector)`。同一個城市、年月、部門只能有一筆，這個自然鍵讓 `load_usage()` 可以重複執行而不重複寫入。

目前資料庫的用電列來自 data.gov.tw 資料集 29935，`source` 為 `data.gov.tw 29935 台電各縣市用電統計（工業）`。collector 只保留 `用電性質 = 工業` 的列，並在寫入前把民國年月轉成西元年、移除售電量的千分位。

### weather_monthly

| 欄位 | 型別 | 可空 | 說明 |
|---|---|---|---|
| `id` | INTEGER | 否 | 主鍵 |
| `city_id` | INTEGER | 否 | 外鍵指向 `cities.id` |
| `year` | INTEGER | 否 | 西元年 |
| `month` | INTEGER | 否 | 月份 1 至 12 |
| `avg_temp_c` | FLOAT | 否 | 月平均氣溫，攝氏 |
| `rainfall_mm` | FLOAT | 是 | 月雨量，缺值以 NULL 表示 |
| `source` | VARCHAR(128) | 否 | 來源標示 |

唯一鍵 `uq_weather_city_ym` 為 `(city_id, year, month)`。雨量允許 NULL，因為部分來源可能只提供氣溫；API 的 `rainfall_mm` 也允許 `null`。

目前 `source` 為 `示範樣本（待接中央氣象署開放資料）`。設定 `CWA_API_KEY` 後，`ingest/cwa_weather.py` 會嘗試抓取 `O-A0001-001` 的逐時觀測，聚合成月平均後覆寫同一組自然鍵；請求失敗或缺少金鑰時回退種子資料，因此 `source` 可能維持示範值。

### tariff_versions

| 欄位 | 型別 | 可空 | 說明 |
|---|---|---|---|
| `version` | VARCHAR(32) | 否 | 主鍵，版本識別字，例如 `2024-10-16` |
| `effective_from` | DATE | 否 | 生效日，建立索引供排序與查最新版 |
| `name` | VARCHAR(96) | 否 | 版本名稱 |
| `fixed_fee_per_month` | FLOAT | 否 | 每月固定費，示範資料為 0 |
| `source_url` | VARCHAR(256) | 否 | 來源網址 |
| `notes` | TEXT | 否 | 備註與免責說明 |

`version` 使用字串而非流水號，讓 CSV、API 與文件可以用同一個識別字溝通。`resolve_version()` 未指定版本時，依 `effective_from` 由新到舊取第一筆。

### tariff_tiers

| 欄位 | 型別 | 可空 | 說明 |
|---|---|---|---|
| `id` | INTEGER | 否 | 主鍵 |
| `version` | VARCHAR(32) | 否 | 外鍵指向 `tariff_versions.version` |
| `season` | VARCHAR(16) | 否 | `summer` 或 `non_summer` |
| `customer_type` | VARCHAR(32) | 否 | 用戶類別，示範資料為 `工業低壓` |
| `tier_no` | INTEGER | 否 | 級距序號，由 1 開始 |
| `min_kwh` | FLOAT | 否 | 級距下界，含 |
| `max_kwh` | FLOAT | 是 | 級距上界，不含；NULL 表示無上限 |
| `rate_per_kwh` | FLOAT | 否 | 該級距每度費率 |

唯一鍵 `uq_tier_identity` 為 `(version, season, customer_type, tier_no)`。同一個版本、季節、用戶類別下的級距序號不可重複。

### ingestion_runs

| 欄位 | 型別 | 可空 | 說明 |
|---|---|---|---|
| `id` | INTEGER | 否 | 主鍵 |
| `source` | VARCHAR(64) | 否 | 蒐集器或來源識別，建立索引 |
| `started_at` | DATETIME | 否 | 開始時間，預設 `datetime.utcnow()` |
| `finished_at` | DATETIME | 是 | 結束時間，執行中為 NULL |
| `status` | VARCHAR(16) | 否 | 預設 `running`，實務值為 `success`、`fallback`、`failed` |
| `rows_written` | INTEGER | 否 | 寫入或更新筆數，預設 0 |
| `message` | TEXT | 否 | 錯誤訊息、筆數摘要或備註 |

時間欄位是無時區的 UTC naive datetime，這是 SQLAlchemy `DateTime` 與 `datetime.utcnow()` 的現行行為。跨時區顯示時要由應用層轉換。`status` 沒有資料庫層的列舉約束，合法值由 `ingest/common.py` 的 `log_run()` 與各 collector 約定。

每次 collector 執行時，`log_run()` 會先插入一列 `running` 並 flush，讓主鍵可用；正常結束時填入 `finished_at`，若 collector 沒有改狀態則設為 `success`；來源失敗但回退種子時，collector 設為 `fallback` 並在 `message` 記錄原因；未處理的例外會設為 `failed`，寫入錯誤訊息後重新拋出。`log_run()` 每次結束都會 commit，因此稽核紀錄不會因為後續交易回滾而消失。

## 唯一性約束

| 約束名稱 | 資料表 | 欄位 | 目的 |
|---|---|---|---|
| `uq_usage_city_ym_sector` | `energy_usage` | `city_id, year, month, sector` | 防止同月同城市同部門重複 |
| `uq_weather_city_ym` | `weather_monthly` | `city_id, year, month` | 防止同月同城市氣候重複 |
| `uq_tier_identity` | `tariff_tiers` | `version, season, customer_type, tier_no` | 防止同版本同條件級距重複 |
| 隱含唯一 | `cities` | `code` | 城市代碼不可重複 |
| 隱含唯一 | `cities` | `name` | 城市名稱不可重複 |
| 主鍵 | `tariff_versions` | `version` | 版本識別字不可重複 |

SQLite 會為唯一約束建立自動索引，`inspect()` 不一定會把這些索引列在一般索引清單中。PostgreSQL 也會以唯一索引實作。

## 索引

| 索引 | 資料表 | 欄位 | 用途 |
|---|---|---|---|
| `ix_cities_code` | `cities` | `code` | 以代碼查城市，唯一 |
| `ix_cities_name` | `cities` | `name` | 以名稱查城市，唯一 |
| `ix_energy_usage_city_id` | `energy_usage` | `city_id` | join 與城市過濾 |
| `ix_energy_usage_year` | `energy_usage` | `year` | 年度查詢與最新年度 |
| `ix_weather_monthly_city_id` | `weather_monthly` | `city_id` | join 與城市過濾 |
| `ix_weather_monthly_year` | `weather_monthly` | `year` | 年度過濾 |
| `ix_tariff_versions_effective_from` | `tariff_versions` | `effective_from` | 取最新生效版本 |
| `ix_tariff_tiers_version` | `tariff_tiers` | `version` | 依版本取級距 |
| `ix_ingestion_runs_source` | `ingestion_runs` | `source` | 依來源查稽核紀錄 |

`month`、`sector`、`season`、`customer_type` 沒有獨立索引。月度查詢通常先由 `city_id` 與 `year` 縮小範圍，再過濾 `month`；以目前資料量（三城市、45 個月、每月一筆）不需要額外索引。若未來加入更多城市或更長期間，再依實際查詢計畫補複合索引。

## 為什麼版本化電價要拆成兩張表

電價不是一個會原地覆寫的常數，而是一組有生效日的公告。如果把費率直接放在單一表或程式常數，會出現三個問題：

1. 歷史試算無法重現。2024 年的電費如果被 2025 年的新費率覆蓋，就無法回答「當時若用這個電價，成本是多少」。
2. 同一版本有多個維度。每個版本包含夏月與非夏月、不同用戶類別、多個級距；拆成 `tariff_tiers` 才能用一般化查詢處理任意級距數，而不是在程式裡寫死五個欄位。
3. 版本中繼資料與費率明細的生命週期不同。`tariff_versions` 保存生效日、名稱、來源與備註，`tariff_tiers` 保存可變的級距內容。載入新版本時可以先刪除該版本的級距再重建，版本本身與其他版本不受影響。

`load_tariffs()` 對版本採 upsert，對級距採「先刪除該版本所有級距，再重新插入」。這個做法讓同一份 CSV 可重複載入，也讓修正某版本的級距不會影響其他版本。代價是載入期間該版本的級距會短暫不存在；正式環境應在單一交易中完成，或先載入到暫存表再切換。

## 領域不變量

資料庫只約束唯一性與外鍵，以下規則由應用層維持：

- `month` 介於 1 與 12。API 的 Query 與 Pydantic 模型會驗證，資料庫沒有 CHECK 約束；`load_usage()` 與 `load_weather()` 也不檢查月份範圍。
- `year` 的 API 範圍是 2023 至 2026，但資料庫可存放其他年度；`domain.DATA_YEAR_MIN` 與 `DATA_YEAR_MAX` 是文件與驗證的依據。用電 collector 會過濾範圍，載入器本身不會。
- `season` 由月份推導：6 至 9 月為 `summer`，其餘為 `non_summer`。資料庫不檢查 `season` 與 `month` 的一致性，因為級距表是獨立的費率目錄。
- `tier_no` 由 1 遞增，`min_kwh` 小於 `max_kwh`，最後一級可為 NULL 上限。電價 collector 的 `_validate_tiers()` 會檢查級距連續、上下界相接與費率為正，但資料庫沒有 CHECK。
- 刪除城市時，ORM 的 `cascade="all, delete-orphan"` 會一併刪除其用電與氣候資料；資料庫層沒有設定 `ON DELETE CASCADE`，直接用 SQL 刪除會被外鍵阻擋。
- `ingestion_runs` 不參與業務查詢，也不影響 API 回應。

## 目前資料量

目前資料庫包含：

- 3 筆城市。
- 135 筆月度用電，3 城市 x 45 個月，期間 2023-01 至 2026-09。
- 135 筆月度氣候，同一期間，目前為示範樣本。
- 2 個電價版本。
- 20 筆電價級距，2 版本 x 2 季節 x 5 級距。
- 5 筆蒐集稽核紀錄，包含成功、回退與失敗範例。

2026 年只到 9 月，因為台電開放資料目前更新到該月。`scripts/verify_project.py` 以「至少」檢查資料量：城市等於 3、用電至少 135、氣候至少 135、版本至少 2、級距至少 20。即時 collector 上線後筆數可能增加，驗收不應假設固定筆數。

`scripts/generate_seed.py` 預設保留現有的真實用電 CSV，只有加 `--force` 才會用合成資料覆寫；氣候與電價 CSV 每次執行都會重新產生。因此重跑種子腳本不會把用電換回示範值，但會把氣候與電價維持在示範狀態。
