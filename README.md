# 台灣工業用電趨勢與電價試算系統（新版）

本專案整合政府開放資料蒐集、資料清洗入庫、FastAPI 查詢/試算 API、互動式 Dashboard，以及用電預測分析報告，提供一個可執行、可展示、可驗收的端到端專題成果。

- **資料範圍**：桃園市、臺中市、高雄市，2023–2026 年月度工業用電。
- **核心能力**：地區比較、歷史趨勢查詢、版本化級距電費試算。
- **新版重點**：補齊驗收/備援腳本與執行紀錄，並收錄工業用電預測分析報告（Ridge 基線模型）與實際 vs 預測圖表。

> 研究邊界：公開區域用電統計不可推算個別企業實際用電或電費；`/energy/cost` 為假設用電量下的級距試算結果。氣候與電價目前為示範/可替換資料，正式報告前應替換為官方版本並標註來源與日期。

---

## 目錄

- [專案現況總覽](#專案現況總覽)
- [資料現況](#資料現況)
- [核心功能](#核心功能)
- [系統架構](#系統架構)
- [快速開始](#快速開始)
- [資料更新（Ingest）](#資料更新ingest)
- [驗收與測試](#驗收與測試)
- [API 一覽](#api-一覽)
- [Dashboard](#dashboard)
- [用電預測分析（新版收錄）](#用電預測分析新版收錄)
- [專案結構](#專案結構)
- [資料來源與清洗規則](#資料來源與清洗規則)
- [已知限制與後續工作](#已知限制與後續工作)
- [相關文件](#相關文件)

---

## 專案現況總覽

| 項目 | 狀態 | 位置 / 證據 |
|---|---|---|
| 三個資料來源蒐集程式（用電 / 電價 / 氣候） | 完成 | `ingest/taipower_usage.py`、`ingest/taipower_rates.py`、`ingest/cwa_weather.py` |
| 清洗、去重、缺值處理、自然鍵 upsert 入庫 | 完成 | `ingest/common.py`、`ingest/load_seed.py` |
| 資料庫設計（SQLite 預設，可切 PostgreSQL） | 完成 | `app/models.py`、`docs/DB_SCHEMA.md` |
| API（9 條路徑，含 Swagger） | 完成 | `app/routers/`、`/docs`、`/openapi.json` |
| 互動式 Dashboard（6 張圖 + 篩選 + 試算器） | 完成 | `app/dashboard/` |
| 備援/同步/還原/切換檢查腳本 | 完成（腳本與手冊） | `scripts/backup_sync.py`、`scripts/failover_check.py`、`docs/DEPLOYMENT_BACKUP.md` |
| 自動化測試與驗收 | 完成 | `tests/`、`scripts/verify_project.py`、`.github/workflows/ci.yml` |
| 用電預測分析報告（AI 選做成果） | 已收錄 | `docs/PREDICTION_REPORT.md`、`app/dashboard/ml_report.html`、`actual_vs_predicted_by_city.png` |

### 最新驗收結果（RUN_LOG 摘要）

- `python scripts/verify_project.py`：**13/13 PASS**（health、DB 筆數、usage/trend/compare/summary/weather/cost API、OpenAPI+Swagger、Dashboard、文件、ingestion audit table）。
- `python -m pytest -q`：**14 passed, 1 warning**。
- 擷取結果：`taipower_usage` success（135 筆，live CSV，僅工業）、`taipower_rates` success（22 筆）、`cwa_weather` fallback（因未設定 `CWA_API_KEY`；本機 `load_seed.py` 會優先載入 `weather_summary.csv`）。
- 備援驗證：`backup_sync.py` dump/restore/verify 通過（local 與 standby 五表筆數一致）。

---

## 資料現況

| 資料 | 狀態 | 筆數 | 說明 |
|---|---|---:|---|
| 工業用電 | 真實快照 | 135 | data.gov.tw 資料集 29935（台電各縣市用電統計），僅保留 `用電性質=工業`，涵蓋 2023-01 至 2026-09，三市各 45 筆 |
| 月度氣候 | 月氣象彙整（可由 CWA API 覆寫） | 144（原始 288） | `data/seed/weather_summary.csv` 涵蓋 2023–2026 共 6 城市 288 筆；入庫時僅保留桃園/台中/高雄 144 筆。缺檔時回退 `cwa_weather.csv` 示範樣本；設定 `CWA_API_KEY` 後可由 collector 抓取 CWA 觀測 |
| 電價級距 | 簡化示範（版本化） | 2 版 / 20 級距 | `2023-04-01`、`2024-10-16`；非台電正式公告值，供試算流程展示 |

**資料判讀原則**：以資料庫 `source` 欄與 API 回傳值為準。Dashboard/簡報不可將示範電價（或回退時的示範氣候）誤述為官方公告數值。

---

## 核心功能

| 功能 | 說明 | 主要 API |
|---|---|---|
| 地區比較 | 比較三縣市同月/同年工業用電量、占比與年增率 | `GET /energy/compare`、`GET /energy/summary` |
| 歷史趨勢 | 查詢 2023–2026 月度用電曲線，並搭配氣溫/雨量 | `GET /energy/trend`、`GET /energy/weather` |
| 電費試算 | 依電價版本、夏月/非夏月、工業低壓級距逐段計算月度電費（透明 breakdown） | `GET /energy/cost`、`POST /energy/cost` |
| 預測分析（報告） | 基於歷史用電+氣象特徵的用電量預測與情境電費試算（Ridge 最佳） | 見 [`docs/PREDICTION_REPORT.md`](docs/PREDICTION_REPORT.md) 與 `/static/ml_report.html` |

### 主要特點

- 城市名稱正規化：支援 `桃園市/桃園/TYN`、`台/臺` 等別名與代碼。
- 電價版本化：`2023-04-01` 與 `2024-10-16` 可各自重現試算，不被新費率覆蓋。
- 夏月定義：6–9 月為夏月，其餘為非夏月（與台電季節分類一致）。
- 自然鍵 upsert：重複執行 `init_db.py` / ingest 不會產生重複月度紀錄。
- 電費透明可解釋：回應含每一級距的用電切片與金額，Dashboard 以橫向級距明細圖（支援金額/占比切換、對數刻度）與明細表呈現。
- 來源失敗可控：collector 失敗可回退種子（`fallback`）並寫入 `ingestion_runs`；`--no-fallback` 可強制報錯。
- 離線可展示：Chart.js 以本地檔案 `app/dashboard/vendor/chart.umd.min.js` 載入。
- 自動文件：FastAPI 產生 Swagger `/docs` 與 OpenAPI `/openapi.json`。

---

## 系統架構

```text
[Taipower CSV / Taipower rates / CWA API]
                  |
                  v
        ingest/ collectors (clean, normalize)
                  |
                  v
        data/seed/*.csv  <--- fallback / snapshot
                  |
                  v
      ingest/load_seed.py (natural-key upsert)
                  |
                  v
   SQLite (default) / PostgreSQL (DATABASE_URL)
                  |
                  v
      app/services (query / compare / cost)
                  |
                  v
      app/routers (FastAPI, Pydantic schemas)
               /   |    \
          /docs  /energy  /static
                        \
                 app/dashboard (Chart.js)
```

- **分層**：router 處理 HTTP/參數/錯誤碼；service 處理查詢與試算邏輯；ORM/model 負責資料表；schema 約束回應契約。
- **部署/備援**：本機單機可跑；正式環境可將 `DATABASE_URL` 指向 PostgreSQL，並以 `backup_sync.py` / `failover_check.py` 執行備份、還原與切換前檢查。

詳見：[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)、[`docs/DEPLOYMENT_BACKUP.md`](docs/DEPLOYMENT_BACKUP.md)。

---

## 快速開始

### 需求

- Python 3.12+（CI 使用 Python 3.12）

### 安裝與啟動

```bash
python -m venv .venv
# Windows PowerShell
# .\.venv\Scripts\Activate.ps1
# macOS/Linux
. .venv/bin/activate

pip install -r requirements.txt
python scripts/init_db.py
uvicorn app.main:app --reload
```

啟動後：

- API 文件（Swagger）：<http://127.0.0.1:8000/docs>
- Dashboard：<http://127.0.0.1:8000/>
- 健康檢查：<http://127.0.0.1:8000/health>

> Windows 也可直接使用 `run_lan.cmd`（會以 `0.0.0.0:8000` 啟動，方便區網展示）。

### 重建本機資料庫

```bash
python scripts/init_db.py --reset
```

`--reset` 會刪除既有資料表後重建，僅在確定要清空本機資料時使用。

---

## 資料更新（Ingest）

```bash
# 三個來源都跑；失敗時回退種子資料
python -m ingest.run_all --source all

# 只跑單一來源
python -m ingest.run_all --source usage
python -m ingest.run_all --source rates
python -m ingest.run_all --source weather

# 來源失敗時直接報錯（不回退）
python -m ingest.run_all --source usage --no-fallback
```

產生/重產示範種子：

```bash
python scripts/generate_seed.py
# 用電 CSV 預設不覆寫（避免覆蓋真實快照）；必要時才加 --force
python scripts/generate_seed.py --force
```

---

## 驗收與測試

```bash
python scripts/verify_project.py
python -m pytest -q
```

- `verify_project.py`：端到端檢查 DB 筆數、9 條 API 路徑、Swagger、Dashboard 靜態檔與圖表、必要文件。
- `pytest`：API 與電費計算測試（目前 14 項）。

等價 Makefile 入口：

```bash
make setup
make init
make run
make ingest
make verify
make test
```

---

## API 一覽

| 方法 | 路徑 | 用途 | 主要參數 |
|---|---|---|---|
| GET | `/health` | 健康檢查與資料庫後端資訊 | 無 |
| GET | `/meta/cities` | 可查詢城市清單 | 無 |
| GET | `/meta/tariffs` | 已載入電價版本 | 無 |
| GET | `/energy/usage` | 月度工業用電量明細 | `city`, `year`, `month`, `sector` |
| GET | `/energy/trend` | 月度用電趨勢序列 | `city`, `start`, `end`, `sector` |
| GET | `/energy/compare` | 縣市用電量比較與年增率 | `year`, `month`, `city`, `sector` |
| GET | `/energy/summary` | 年度總用電量與占比 | `year`, `city`, `sector` |
| GET | `/energy/weather` | 月平均氣溫與雨量 | `city`, `start`, `end` |
| GET | `/energy/cost` | 以查詢參數試算電費 | `monthly_kwh`, `month`, `tariff_version`, `customer_type` |
| POST | `/energy/cost` | 以 JSON 內容試算電費 | `monthly_kwh`, `month`, `city`, `tariff_version`, `customer_type` |

範例：

```bash
curl "http://127.0.0.1:8000/energy/trend?city=桃園市&start=2023-01&end=2026-09"
curl "http://127.0.0.1:8000/energy/compare?year=2024&month=6"
curl "http://127.0.0.1:8000/energy/cost?monthly_kwh=500000&month=7&tariff_version=2024-10-16"
```

完整參數與回應格式見 [`docs/API.md`](docs/API.md)。

---

## Dashboard

`app/dashboard/` 為單頁靜態 Dashboard（由 FastAPI 掛載於 `/static`，首頁 `/` 回傳 `index.html`），直接呼叫同一組 API。

- **6 張圖表**：年度總用電量、月度用電趨勢、城市用電占比、年增率、用電量與月均溫雙軸、電費級距堆疊。
- **篩選互動**：城市多選、起始年份、結束年份、月份（變更後 debounce 約 300ms 自動重查）。
- **KPI 卡**：期間總用電量、用電最高城市、試算總電費、平均單位電價。
- **電費試算器**：輸入單月 kWh / 月份 / 電價版本，即時顯示級距拆解與堆疊圖。
- **離線可用**：Chart.js 使用本地 `vendor/chart.umd.min.js`。

---

## 用電預測分析（新版收錄）

本版將「工業用電預測（AI 選做）」的分析成果納入專案文件，對應檔案：

- `prediction_report.md`：預測專案說明（資料來源/處理/特徵/模型/指標/流程）
- `actual_vs_predicted_by_city.png`：三城市實際 vs 預測對照圖

### 方法摘要（來自 prediction_report）

- **架構**：兩段式混合（非深度學習）
  1. ML 預測用電量（kWh）：以歷史用電 + 氣象特徵做月度預測。
  2. 規則引擎試算電費：依季節與費率版本套用級距費率，支援 `base` / `hike_5pct` / `hike_10pct` 情境。
- **候選模型**：`seasonal_naive`（baseline）、`ridge`、`elasticnet`、`hist_gradient_boosting`。
- **切分與選模**：時間切分（holdout 測試區間），以 holdout RMSE 最小者選為最佳模型。
- **特徵（9 項）**：`month_sin`, `month_cos`, `is_summer`, `is_cny_month`, `cdd`, `avg_temp_c_sq`, `lag_1`, `lag_12`, `rolling_mean_3`。

### 模型準確度（Holdout / CV）

| 模型 | Holdout MAE (kWh) | Holdout MAPE (%) | Holdout RMSE (kWh) | CV MAE (kWh) | CV MAPE (%) | CV RMSE (kWh) |
|---|---:|---:|---:|---:|---:|---:|
| seasonal_naive (baseline) | 46,155,533.74 | 2.85 | 58,485,949.44 | 60,986,982.63 | 3.97 | 78,417,802.67 |
| **ridge（最佳）** | **42,123,781.66** | **2.60** | **52,626,739.61** | **40,237,098.82** | **2.65** | **57,592,186.54** |
| elasticnet | 57,801,711.29 | 3.64 | 72,315,718.88 | 63,881,463.67 | 4.21 | 79,330,628.50 |
| hist_gradient_boosting | 48,061,104.13 | 2.96 | 55,058,577.02 | 70,391,155.43 | 4.56 | 84,032,021.64 |

**解讀**：Ridge 在 Holdout 與 CV 的 MAE/MAPE/RMSE 均優於其他候選模型，因此作為最佳模型；HistGradientBoosting 在 holdout 接近但 CV 誤差較高，顯示在目前小樣本/月度序列下泛化較不穩定。

### 實際 vs 預測圖

![三縣市實際 vs 預測（2023-2026）](actual_vs_predicted_by_city.png)

### 預測報告註記（重要）

- `prediction_report.md` 為獨立模型實驗工作區的分析報告收錄版；報告中提到的 `scripts/prepare_data.py` / `train.py` / `predict.py`、`configs/default.yaml`、`models/`、`reports/metrics.json` 等訓練管線檔案**不在本倉庫**（本倉庫收錄的是報告與圖表成果）。
- 報告亦記錄了實驗工作區的資料對接問題（raw 氣象檔名不一致導致 prepare 腳本失敗）與特徵工程待確認點（`rolling_mean_3` 是否含當期值、`is_cny_month` 規則定義）。後續若要將預測流程產品化進本系統，應先統一資料契約與特徵定義，再接入 API/排程。

---

## 專案結構

```text
.
├── app/
│   ├── main.py                 # FastAPI 入口、CORS、靜態掛載、health
│   ├── config.py               # 環境變數與路徑
│   ├── database.py             # SQLAlchemy engine / session
│   ├── domain.py               # 城市別名、產業、季節等領域常數
│   ├── models.py               # ORM 資料表（6 張）
│   ├── schemas.py              # Pydantic 請求/回應模型
│   ├── routers/                # energy / meta API 路由
│   ├── services/               # usage / trend / cost 商業邏輯
│   └── dashboard/              # 單頁 Dashboard（HTML/CSS/JS + vendor Chart.js + ml_report.html）
├── ingest/                     # 三個來源 collector + 共用工具 + seed loader
├── scripts/                    # init/generate/verify/backup/failover
├── data/seed/                  # 用電快照、月氣象彙整/示範樣本、電價 CSV
├── tests/                      # pytest（API / cost）
├── docs/                       # 架構、DB、API、資料來源、部署、決策、簡報、預測報告
├── actual_vs_predicted_by_city.png
├── run_lan.cmd                 # Windows 區網啟動腳本（0.0.0.0:8000）
├── README.md
├── RUN_LOG.md
├── project.md
└── .github/workflows/ci.yml
```

---

## 資料來源與清洗規則

### 來源

- **工業用電（真實快照）**：data.gov.tw 資料集 29935（台電各縣市用電統計 CSV）。collector 轉換民國年月、移除千分位、僅保留 `用電性質=工業`，以城市/年月/部門去重。
- **電價（簡化示範，版本化）**：`ingest/taipower_rates.py` 支援 `TAIPOWER_RATE_TABLE` 指定 CSV，或對台電公開頁面做最佳努力 HTML 解析；失敗回退 `data/seed/`。目前 CSV 級距仍為簡化示範值。
- **氣候（月氣象彙整，可由 CWA API 覆寫）**：`ingest/load_seed.py` 會優先載入 `data/seed/weather_summary.csv`（2023–2026，6 城市 288 筆，入庫保留桃園/台中/高雄 144 筆）；若缺檔則回退 `data/seed/cwa_weather.csv`。設定 `CWA_API_KEY` 後可執行 `ingest/cwa_weather.py` 嘗試抓取 CWA Open Data `O-A0001-001`。

### 清洗重點

- 城市/別名正規化（`台/臺`、縣市名稱、代碼）。
- 年月/數值型別檢查（月份 1–12、用電量 > 0、不可為空）。
- 自然鍵去重與 upsert（避免重跑產生重複紀錄）。
- 電價版本獨立保存（版本 + 季節 + 用戶類別 + 級距唯一）。
- 每次 ingest 寫入 `ingestion_runs`（`success` / `fallback` / `failed`）供稽核追蹤。

詳見 [`docs/DATA_SOURCES.md`](docs/DATA_SOURCES.md)。

---

## 已知限制與後續工作

- **電價尚未全面接官方公告值**：目前儀表板用電為真實快照、氣候優先載入 `weather_summary.csv`（2023–2026 月彙整），但電價級距仍為簡化示範資料；正式報告前應替換為台電公告費率並標註版本與抓取日。
- **`/health` 監控判讀**：資料庫查詢失敗時會回傳 HTTP `503` 與 `status: "error"`、`cities: 0`；但若資料庫連線正常且為空庫（`cities: 0`）仍回傳 HTTP `200`，監控時應同時檢查狀態碼與 `cities`。
- **API 尚未產品化**：無認證、無 rate limit、無分頁；CORS 目前允許 `*`（僅適合 demo/內部）。
- **Schema 演進**：尚未導入 Alembic，`create_all()` 不處理既有欄位遷移。
- **PostgreSQL 驅動未內建於 requirements**：切換 PostgreSQL 前需另外安裝 `psycopg`。
- **備援驗證範圍**：`scripts/backup_sync.py` 與 `scripts/failover_check.py` 的筆數驗證涵蓋五個表（`cities`、`energy_usage`、`weather_monthly`、`tariff_versions`、`tariff_tiers`），未涵蓋 `ingestion_runs`。
- **預測流程尚未整合進本倉庫 API**：目前收錄的是報告與圖表成果（見 [`docs/PREDICTION_REPORT.md`](docs/PREDICTION_REPORT.md) 與 `/static/ml_report.html`）；訓練腳本位於獨立訓練工作區，若要上線需補齊訓練管線、資料契約、模型版本管理與推論端點。

---

## 相關文件

- [RUN_LOG.md](RUN_LOG.md)：本次建置/驗收/備援執行紀錄
- [docs/PREDICTION_REPORT.md](docs/PREDICTION_REPORT.md)：用電預測分析報告（模型、特徵、指標、流程）
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)：系統架構
- [docs/DB_SCHEMA.md](docs/DB_SCHEMA.md)：資料庫設計
- [docs/API.md](docs/API.md)：API 文件
- [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md)：資料來源與清洗
- [docs/DEPLOYMENT_BACKUP.md](docs/DEPLOYMENT_BACKUP.md)：部署、備份與故障切換
- [docs/PRESENTATION.md](docs/PRESENTATION.md)：簡報內容
- [docs/DECISIONS.md](docs/DECISIONS.md)：技術決策紀錄
- [project.md](project.md)：課程專題需求
