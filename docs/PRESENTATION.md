# 專題簡報內容

主題：台灣工業用電趨勢與電價試算系統

對象：2023 至 2026 年桃園市、臺中市、高雄市的工業部門月度用電。電價以明確版本試算；企業用電量採假設情境。以下內容可直接拆成投影片，並以 `docs/` 的圖表與程式碼作為附件。

> 簡報資料聲明：用電是 data.gov.tw 資料集 29935 的真實快照，涵蓋 2023-01 至 2026-09；氣候與電價目前是 `scripts/generate_seed.py` 產生的示範資料。口頭報告時必須分開說明，不能把整張圖稱為官方統計，也不能用區域用電推論個別企業。

## 1. 主題介紹

台灣的工業用電占整體用電的重要比例，但公開資料多以縣市與部門聚合呈現，難以直接回答「不同城市的工業用電如何變化」、「夏季電價對成本影響多少」這類問題。本專題建立一個可查詢、可比較、可試算的系統，將三個工業城市的月度用電、月度氣候與版本化電價放在同一個資料模型裡。

### 研究範圍

| 項目 | 範圍 |
|---|---|
| 城市 | 桃園市、臺中市、高雄市 |
| 時間 | 2023 至 2026 年，月度；用電資料目前到 2026-09 |
| 部門 | 工業 |
| 電價 | 2023-04-01 與 2024-10-16 兩個示範版本，工業低壓，五級距 |
| 季節 | 夏月 6 至 9 月，非夏月其餘月份 |
| 用電情境 | 由使用者輸入假設的月度 kWh，不代表任何個別企業 |

### 三項核心功能

1. 地區比較：同月或同年比較三縣市的用電量、占比與年增率。
2. 歷史趨勢：查詢月度用電曲線，並搭配氣溫與雨量觀察季節性。
3. 電費試算：依電價版本與季節，逐段計算級距電費，回傳每個級距的金額。

### 研究邊界

- 公開區域用電不能推算個別企業的實際用電或電費。
- 電費試算使用簡化級距，不含基本電費、功率因數、時間電價與契約容量。
- 氣候與電價是示範資料，不能用來宣稱真實氣候趨勢或台電正式費率。
- 氣溫與用電的相關性不是因果關係。
- 2026 年只有 9 個月資料，不能當成完整年度比較。

## 2. 任務分工

三位成員為 **Dennis**、**Thomas** 與 **Gabriel**，各負責一個資料來源，並共同維護資料庫、API、Dashboard、雲端備援與文件（若實際分工順序與下表不同，可依團隊確認結果調整）。

| 成員 | 負責資料源 | 主要工作 | 共同工作 |
|---|---|---|---|
| Dennis | 台電縣市工業用電統計 | data.gov.tw 資料集 29935 確認、`taipower_usage.py`、城市與部門清洗、`usage` 查詢與比較 API | 資料庫 schema、API 契約、Dashboard、備份演練、文件與簡報 |
| Gabriel | 台電電價公告 | `taipower_rates.py`、版本與級距建模、`cost` 試算服務、電價 API | 同上 |
| Thomas | 中央氣象署氣候資料 | `cwa_weather.py`、CWA API key、`weather_summary.csv` 月平均氣溫與雨量清洗、`weather` API、UI 調整與 ML 預測報告 | 同上 |

### 分工原則

- 每個資料源都有單一負責人，從蒐集、清洗、欄位映射到 API 輸出都要能解釋。
- 資料庫 schema 由三人共同審查，避免各自為政造成欄位衝突。
- 電費試算的公式由 Gabriel 主導，但 Dennis 與 Thomas 要用實際查詢結果驗算。
- Dashboard 與簡報由三人共同排練，確保每個人都能說明整體架構，而不只熟悉自己的資料源。

## 3. 工作時程

以下為規劃時程，實際完成日以 Git commit 與 PR 紀錄為準。目前核心 API、資料模型、三個蒐集器、六圖 Dashboard、備份與切換腳本、14 個自動化測試都已完成；剩餘工作是文件定稿、資料來源正式化與口頭演練。

```mermaid
gantt
    title 專題時程 2026/12/09 - 2026/12/28
    dateFormat YYYY-MM-DD
    axisFormat %m/%d
    section 規劃與蒐集
    題目確認與資料源盤點 :a1, 2026-12-09, 2d
    欄位規格與 API 契約 :a2, after a1, 2d
    台電用電統計蒐集 :a3, after a2, 3d
    台電電價蒐集 :a4, after a2, 3d
    氣象署 API 蒐集 :a5, after a2, 3d
    section 資料庫與 API
    清洗與資料庫匯入 :a6, after a3, 3d
    FastAPI 與電費試算 :a7, 2026-12-17, 4d
    section 展示與維運
    Dashboard 六張圖 :a8, 2026-12-19, 5d
    雲端備援與切換演練 :a9, 2026-12-22, 4d
    section 交付
    文件與簡報 :a10, 2026-12-24, 4d
    成果驗收 :milestone, m1, 2026-12-28, 0d
```

### 里程碑

- M1 資料源與欄位確認：三個來源都能說明資料集、欄位、單位與更新頻率；用電已確認是資料集 29935 的工業月資料。
- M2 資料庫可重現：`python scripts/init_db.py` 在乾淨環境建立六個表並載入種子，重跑不產生重複月度列。
- M3 API 可展示：`/docs` 可完成查詢、比較、趨勢與電費試算，`scripts/verify_project.py` 的 13 項檢查全部通過。
- M4 Dashboard 可操作：六張圖與城市、期間、月份篩選可運作，電費試算器可即時更新橫向級距明細圖（金額/占比切換、對數刻度）與明細表。
- M5 備援可驗證：`backup_sync.py` 完成 dump、restore、sync、verify，`failover_check.py` 完成切換前主備檢查。
- M6 文件與簡報完成：README、七份 docs 與口頭報告一致，內容以已實作的功能為準。

## 4. 資料源介紹與蒐集規劃

### 三個來源

| 來源 | 目標資料 | 方法 | 主要欄位 | 目前狀態 |
|---|---|---|---|---|
| data.gov.tw 資料集 29935 | 三城市 2023 至 2026 月度工業用電 | 下載台電資源檔 CSV，`ingest/taipower_usage.py` | 城市、年、月、部門、kWh、來源 | 真實快照，135 筆，2023-01 至 2026-09 |
| taipower.com.tw 電價公告 | 版本、生效日、季節、用戶類別、級距費率 | `TAIPOWER_RATE_TABLE` CSV 覆寫，或公告頁 HTML 最佳努力解析，`ingest/taipower_rates.py` | 版本、生效日、季節、級距上下界、費率 | 示範級距，2 版 20 筆，非官方數值 |
| opendata.cwa.gov.tw 氣象開放資料 | 三城市月度平均氣溫與雨量 | 官方 REST API `O-A0001-001`，需要 `CWA_API_KEY`，`ingest/cwa_weather.py` | 城市、年、月、氣溫、雨量、來源 | 示範 CSV，135 筆 |

### 蒐集規劃

```text
手動或排程
  |
  +--> 取得原始資料
  +--> 欄位映射與單位確認
  +--> 城市別名正規化
  +--> 缺值與空白處理
  +--> 自然鍵 upsert
  +--> 更新 ingestion_runs
```

- 用電資料必須確認是「工業部門」且是「縣市月資料」，不可誤用住宅或全市總量。
- 電價資料必須保存版本與生效日，不能只留下最新費率。
- 氣候資料必須確認是月平均，且城市對應到正確測站。
- 三個 collector 共用 `ingest/common.py` 的 HTTP client 與解析工具，失敗時回退 `data/seed/`；加 `--no-fallback` 則直接報錯。
- 連線失敗、金鑰缺失或格式變更時，不覆寫既有資料，而是記錄失敗並保留前一次成功結果。

### 清洗與驗證

| 規則 | 做法 |
|---|---|
| 城市別名 | 「桃園」、「桃園縣」對到桃園市；「台中」、「臺中」對到臺中市；「高雄」、「高雄縣」對到高雄市 |
| 台與臺 | 比對前將「台」換成「臺」 |
| 部門 | 用電 collector 只保留「工業」列；空白部門在載入器預設工業 |
| 年月 | 台電民國年月轉西元，例如 `11509` 轉為 2026-09；年度限 2023 至 2026，月份限 1 至 12 |
| 缺值 | 雨量空白存 NULL；級距上界空白代表無上限 |
| 異常值 | 用電量必須大於 0 且不大於 1 兆 kWh，避免解析錯誤的荒謬值 |
| 重複 | 用電以城市、年、月、部門唯一；氣候以城市、年、月唯一；級距以版本、季節、用戶類別、序號唯一 |
| 電價版本 | 版本 upsert；該版本級距先刪再插，確保重跑一致 |
| 驗收 | 三城市、用電至少 135、氣候至少 135、版本至少 2、級距至少 20 |

### 資料血緣

`ingestion_runs` 記錄 `source`、`started_at`、`finished_at`、`status`、`rows_written`、`message`。`ingest/common.py` 的 `log_run()` 在每次 collector 執行時建立 `running` 紀錄，結束時更新為 `success`、`fallback` 或 `failed`。目前資料庫有 5 筆稽核紀錄，包含用電成功、網路失敗回退、再次成功、電價成功與氣候缺金鑰回退。`scripts/init_db.py` 與 `scripts/generate_seed.py` 不寫入此表。

### 法規與推論限制

公開區域用電不能推算個別企業的實際電費。簡報與 Dashboard 把真實用電與示範氣候、示範電價分開標示，並遵守資料來源的授權與速率限制。Dashboard 頁首已改為標明用電是台電真實開放資料、電價與氣候是示範資料；判斷個別資料性質時仍應以資料庫 `source` 欄為準。

## 5. 資料庫設計與系統架構圖

### 系統架構

```mermaid
flowchart LR
    SRC["三個開放資料來源"] --> ING["蒐集與清洗<br/>ingest/ 三個 collector"]
    ING --> DB[("SQLite 或 PostgreSQL<br/>六個資料表")]
    DB --> API["FastAPI + Pydantic<br/>routers + services"]
    API --> DASH["Chart.js Dashboard<br/>六張圖"]
    API --> DOC["Swagger /docs"]
    DB --> OPS["備份與雲端 standby<br/>backup_sync + failover_check"]
```

分層與部署細節見 `docs/ARCHITECTURE.md`。重點是 router 只處理 HTTP，service 處理查詢與試算，ORM 負責持久化，Dashboard 只呼叫 API。

### 六個資料表

| 資料表 | 主鍵 | 關鍵欄位 | 關係與約束 |
|---|---|---|---|
| `cities` | `id` | `code`、`name`、`region` | 代碼與名稱唯一 |
| `energy_usage` | `id` | `city_id`、`year`、`month`、`sector`、`usage_kwh` | 外鍵到城市；城市加年月加部門唯一 |
| `weather_monthly` | `id` | `city_id`、`year`、`month`、`avg_temp_c`、`rainfall_mm` | 外鍵到城市；城市加年月唯一 |
| `tariff_versions` | `version` | `effective_from`、`name`、`fixed_fee_per_month`、`source_url` | 版本字串主鍵 |
| `tariff_tiers` | `id` | `version`、`season`、`customer_type`、`tier_no`、`min_kwh`、`max_kwh`、`rate_per_kwh` | 外鍵到版本；版本加季節加類別加序號唯一 |
| `ingestion_runs` | `id` | `source`、`started_at`、`finished_at`、`status`、`rows_written`、`message` | 無外鍵，獨立稽核 |

### 為什麼電價要版本化

如果只保留最新費率，歷史試算就無法重現。將 `tariff_versions` 與 `tariff_tiers` 拆開，可以保存每個公告版本的生效日與級距，並用 `version` 讓試算明確指定版本。代價是多一次 join 與載入時的級距重建，但換來可重現性與可稽核性。完整 ER 圖與欄位說明見 `docs/DB_SCHEMA.md`。

## 6. 分析結果 Dashboard 與 API 功能說明

### 展示原則

用電是真實快照，因此年度總量、月度趨勢、城市占比與年增率可以直接討論三城市的相對關係。氣候與電價是示範資料，相關圖表只能展示系統能力與計算方法，不能宣稱真實氣候趨勢或台電正式費率。

### Dashboard 實際功能

`app/dashboard/` 已完成，`/` 直接回傳 `index.html`，`/static` 掛載同一個目錄。Chart.js 使用本地 `vendor/chart.umd.min.js`，不依賴 CDN。六張圖如下：

| 圖表 | 資料來源 | 互動 |
|---|---|---|
| 年度總用電量長條圖 | `/energy/summary` | 年度 |
| 三城市月度用電趨勢線圖 | `/energy/trend` | 城市、起訖年月 |
| 城市用電占比環圈圖 | `/energy/compare` | 年度、月份 |
| 年增率長條圖 | `/energy/compare` | 年度、月份 |
| 用電量與月均溫雙軸折線圖 | `/energy/trend`、`/energy/weather` | 城市、起訖年月 |
| 電費試算級距明細圖與明細表 | `/energy/cost` | kWh、月份、版本、顯示模式、對數刻度 |

Dashboard 另有城市多選、起始年份、結束年份、月份篩選，變更後約 300 毫秒 debounce 重新查詢；四個資料端點以 `Promise.allSettled` 並行送出。KPI 顯示期間總用電量、用電最高城市、試算總電費與平均單位電價。Dashboard 沒有直接呼叫 `/energy/usage`，明細查詢仍以 Swagger 或 curl 操作。

### API 功能

| 功能 | 端點 | 說明 |
|---|---|---|
| 健康檢查 | `GET /health` | 資料庫後端與城市筆數 |
| 城市清單 | `GET /meta/cities` | 三個城市與區域 |
| 電價版本 | `GET /meta/tariffs` | 版本、生效日、備註 |
| 用電明細 | `GET /energy/usage` | 城市、年、月、部門 |
| 用電趨勢 | `GET /energy/trend` | 月度序列，支援期間 |
| 縣市比較 | `GET /energy/compare` | 占比與年增率 |
| 年度彙總 | `GET /energy/summary` | 總量、月平均、占比 |
| 氣候 | `GET /energy/weather` | 月平均氣溫與雨量 |
| 電費試算 | `GET /energy/cost`、`POST /energy/cost` | 版本化級距與明細 |

### 示範操作

1. 啟動 `uvicorn app.main:app --reload`。
2. 開啟 `/`，展示六張圖與城市、年份、月份篩選。
3. 開啟 `/docs`，依序執行 `/meta/cities`、`/energy/trend?start=2023-01&end=2026-09`、`/energy/compare?year=2024&month=6`。
4. 執行 `/energy/cost?monthly_kwh=500000&month=7&tariff_version=2024-10-16`，展示 `breakdown` 如何逐段計算。
5. 切換 `month=1`，比較夏月與非夏月總額；再切換 `tariff_version=2023-04-01`，展示版本化費率。

### 可回答與不可回答的問題

可以回答：

- 指定城市在某年某月的工業用電量是多少。
- 三城市在同月或同年的用電占比與年增率。
- 在假設 kWh 與指定電價版本下，級距電費如何組成。

不能回答：

- 某家企業的實際電費。
- 真實縣市用電變化的因果原因。
- 未提供年度或未滿 12 個月資料的真實全年平均。
- 台電正式帳單中的基本電費、功率因數與時間電價。
- 真實氣候趨勢或官方電價水準，因為這兩類目前是示範資料。

## 7. 碰到困難以及如何解決

| 困難 | 影響 | 解法 | 證據或狀態 |
|---|---|---|---|
| 公開資料不確定哪個資料集才是縣市工業月資料 | 可能誤用住宅或全市總量 | 確認資料集 29935、部門欄位與地理層級，只保留工業列 | `ingest/taipower_usage.py`；`source` 為 `data.gov.tw 29935 台電各縣市用電統計（工業）` |
| 開放資料平台與網路不一定可達 | 展示環境可能抓不到資料 | 先提供決定性種子 CSV，讓 API 與 Dashboard 可重現；蒐集器成功後再覆寫 | `scripts/generate_seed.py`、`data/seed/`、`ingest/run_all.py` 的回退機制 |
| 「台」與「臺」、縣市改制別名造成比對失敗 | 同一城市被視為不同鍵 | 在 `domain.normalize_city()` 統一正規化別名 | `app/domain.py` 已實作 |
| 電價會改版，舊試算不能重現 | 歷史比較失去意義 | 版本化 `tariff_versions` 與 `tariff_tiers`，試算可指定版本 | `app/models.py`、`app/services/cost.py` |
| 電價表欄位多，容易把級距或季節寫死 | 無法處理不同版本或用戶類別 | 級距正規化為多列，以版本、季節、用戶類別、序號唯一 | `uq_tier_identity` 與 `load_tariffs()` |
| 台電電價頁面改版會讓 HTML 解析失效 | 無法自動取得官方費率 | 提供 `TAIPOWER_RATE_TABLE` CSV 覆寫與級距驗證，失敗時回退種子 | `ingest/taipower_rates.py` 的 `_validate_tiers()` |
| 氣象 API 需要金鑰與測站核對 | 即時氣候抓取可能失敗 | 以 `Authorization` 參數送出金鑰；失敗時記錄 `fallback` 與原因並保留示範資料 | `ingest/cwa_weather.py`、`ingestion_runs` 的 `fallback` 紀錄 |
| SQLite 與 PostgreSQL 語法或型別差異 | 換庫後查詢失敗 | 使用 SQLAlchemy ORM 與參數化查詢，避免原生 SQL | `app/database.py` 依 `DATABASE_URL` 切換 |
| 雲端備援與手動切換需要可驗證流程 | 無法確認回復點 | 提供 `backup_sync.py` 的 dump、restore、sync、verify，以及 `failover_check.py` 的主備檢查 | 兩腳本已可執行；驗證涵蓋五個表與最新期間 |
| Dashboard 沒有前端建置流程 | 圖表整合與狀態管理較手動 | 使用 Chart.js 單頁，直接呼叫 API；以 `verify_project.py` 檢查 canvas 與端點 | Dashboard 已完成六張圖，本地 Chart.js |
| 公開區域資料容易被誤讀成企業電費 | 簡報結論可能誤導 | 在 API 回應、README、簡報都加免責說明；電費輸入明確標示為假設 | `CostOut.disclaimer` 與文件 |
| 需要自動化回歸檢查 | 手動驗收容易漏項 | 建立 `tests/`，涵蓋 API 與電費計算，CI 依序產生種子、建庫、跑測試與驗收 | `pytest` 14 個測試通過；`verify_project.py` 13 項通過 |

### 團隊學到的三件事

1. 資料血緣與版本控制不是附加功能，而是讓結果可被追問的前提。
2. 先把資料模型與 API 契約定清楚，Dashboard 與蒐集器才能平行開發。
3. 示範資料可以讓系統先跑起來，但必須在每個輸出與簡報頁標明；真實與示範資料混用時，`source` 欄是最低限度的區分方式。

## 附錄：口頭報告建議節奏

| 時間 | 內容 |
|---|---|
| 1 分鐘 | 主題、範圍、三項核心功能 |
| 1 分鐘 | 三位成員與各自資料源 |
| 1 分鐘 | 甘特圖與目前進度 |
| 2 分鐘 | 三個資料源、清洗規則、備援與血緣 |
| 2 分鐘 | 六表 ER 與系統架構 |
| 3 分鐘 | Dashboard 與 API 現場操作 |
| 2 分鐘 | 困難、解法、限制與下一步 |

現場操作前先確認資料庫已初始化、`/docs` 可開、Dashboard 可載入六張圖，並先跑一次 `python scripts/verify_project.py`。若網路不可用，直接展示本地 Chart.js 與種子資料，不要用截圖假裝即時功能。
