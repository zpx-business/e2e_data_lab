# 台灣工業用電趨勢與電價試算系統

以桃園市、臺中市、高雄市為對象，整理 2023 至 2026 年工業部門的月度用電量，結合月度氣候資料與版本化電價級距，提供查詢、縣市比較與電費試算。後端使用 FastAPI，資料庫預設 SQLite，可透過 `DATABASE_URL` 切換 PostgreSQL，前端是單頁 Chart.js Dashboard。

## 資料現況

| 資料 | 狀態 | 筆數 | 說明 |
|---|---|---|---|
| 工業用電 | 真實快照 | 135 | data.gov.tw 資料集 29935，台電各縣市用電統計，只保留 `用電性質 = 工業`，涵蓋 2023-01 至 2026-09 |
| 月度氣候 | 示範樣本 | 135 | 同一期間的合成月均溫與雨量；設定 `CWA_API_KEY` 後 collector 會嘗試抓取氣象署觀測，失敗時回退示範資料 |
| 電價級距 | 簡化示範 | 2 版 20 級距 | `2023-04-01` 與 `2024-10-16`，非台電正式公告值 |

用電量是政府開放資料的區域聚合統計，不是個別企業資料。氣候與電價目前是示範資料，圖表與簡報必須清楚標示。公開區域用電不能推算個別企業的實際用電或電費；`/energy/cost` 的結果是依假設用電量與簡化級距產生的情境試算。

## 三項核心功能

| 功能 | 說明 | 主要 API |
|---|---|---|
| 地區比較 | 比較三縣市同月或同年的工業用電量、占比與年增率 | `GET /energy/compare`、`GET /energy/summary` |
| 歷史趨勢 | 查詢 2023 至 2026 年的月度用電曲線，並搭配氣溫與雨量 | `GET /energy/trend`、`GET /energy/weather` |
| 電費試算 | 依電價版本、夏月或非夏月、工業低壓級距，逐段計算月度電費 | `GET /energy/cost`、`POST /energy/cost` |

## 主要特點

- 城市名稱支援「桃園市」、「桃園」、「TYN」等名稱、別名與代碼，程式會將「台」與「臺」正規化後再查詢。
- 電價以版本區分，`2023-04-01` 與 `2024-10-16` 兩版可各自重現試算結果，不會被最新費率覆蓋。
- 夏月定義為 6 月至 9 月，非夏月為其餘月份，與台電電價表的季節分類一致。
- 載入器以自然鍵更新資料，重複執行 `python scripts/init_db.py` 不會產生重複的月度紀錄。
- 電費回應包含每一個級距的用電切片與金額，Dashboard 直接畫成堆疊圖，方便檢查計算。
- 三個 collector 共用 `ingest/common.py` 的 HTTP client 與 `ingestion_runs` 稽核紀錄；失敗時可回退種子資料，`--no-fallback` 則直接報錯。
- Dashboard 的 Chart.js 已放在 `app/dashboard/vendor/`，考場或無網路環境也能載入。
- Swagger 文件由 FastAPI 自動產生，互動式文件位於 `/docs`，OpenAPI JSON 位於 `/openapi.json`。
- `pytest` 有 14 個測試，CI 會依序產生種子、建庫、跑測試與端到端驗收。

## 系統架構摘要

資料由 `ingest/` 的三個 collector 取得並清洗，或由 `data/seed/*.csv` 直接載入，經 `ingest/load_seed.py` 以自然鍵 upsert 寫入 SQLite 或 PostgreSQL。FastAPI 的 router 只處理 HTTP 參數與錯誤碼，查詢與試算邏輯放在 `app/services/`，回應格式由 `app/schemas.py` 的 Pydantic 模型約束。Dashboard 以靜態檔案掛載在 `/static`，`/` 回傳 `app/dashboard/index.html`。

完整分層、部署拓撲與備援位置見 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

## 快速開始

需求：Python 3.12 以上。CI 使用 Python 3.12，本機亦可以更新的版本執行。

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python scripts/init_db.py
uvicorn app.main:app --reload
```

啟動後：

- API 文件：<http://127.0.0.1:8000/docs>
- Dashboard：<http://127.0.0.1:8000/>
- 健康檢查：<http://127.0.0.1:8000/health>

`python scripts/init_db.py` 會建立六個資料表並載入 `data/seed/` 的資料。若需要清空重建：

```bash
python scripts/init_db.py --reset
```

`--reset` 會先刪除既有資料表，請只在確定要重建本機資料時使用。

### 更新資料

```bash
# 三個來源都跑；失敗時回退種子資料
python -m ingest.run_all --source all

# 只跑單一來源
python -m ingest.run_all --source usage
python -m ingest.run_all --source rates
python -m ingest.run_all --source weather

# 來源失敗時直接報錯，不接受回退
python -m ingest.run_all --source usage --no-fallback
```

`python scripts/generate_seed.py` 會重新產生氣候與電價的示範 CSV。用電 CSV 只有在加 `--force` 時才會覆寫，避免把目前的真實快照換回合成資料。

### 驗收與測試

```bash
python scripts/verify_project.py
python -m pytest -q
```

`verify_project.py` 會檢查資料庫筆數、九條 API 路徑、Swagger、Dashboard 檔案與六個圖表、文件齊全度，全部通過才回傳 0。

也可以使用 Makefile 的等價入口：

```bash
make setup
make init
make run
make ingest
make verify
make test
```

## API 一覽

| 方法 | 路徑 | 用途 | 主要參數 |
|---|---|---|---|
| GET | `/health` | 健康檢查與資料庫後端資訊 | 無 |
| GET | `/meta/cities` | 可查詢的城市清單 | 無 |
| GET | `/meta/tariffs` | 已載入的電價版本 | 無 |
| GET | `/energy/usage` | 月度工業用電量明細 | `city`、`year`、`month`、`sector` |
| GET | `/energy/trend` | 月度用電趨勢序列 | `city`、`start`、`end`、`sector` |
| GET | `/energy/compare` | 縣市用電量比較與年增率 | `year`、`month`、`city`、`sector` |
| GET | `/energy/summary` | 年度總用電量與占比 | `year`、`city`、`sector` |
| GET | `/energy/weather` | 月平均氣溫與雨量 | `city`、`start`、`end` |
| GET | `/energy/cost` | 以查詢參數試算電費 | `monthly_kwh`、`month`、`tariff_version`、`customer_type` |
| POST | `/energy/cost` | 以 JSON 內容試算電費 | `monthly_kwh`、`month`、`city`、`tariff_version`、`customer_type` |

完整參數、範例請求和回應 JSON 見 [docs/API.md](docs/API.md)。

## Dashboard

`app/dashboard/` 提供單頁 Dashboard，直接呼叫同一組 API：

- 六張圖：年度總用電量、月度用電趨勢、城市用電占比、年增率、用電量與月均溫雙軸、電費級距堆疊。
- 篩選：城市多選、起始年份、結束年份、月份。變更後約 300 毫秒自動重新查詢。
- KPI：期間總用電量、用電最高城市、試算總電費、平均單位電價。
- 電費試算器：輸入單月 kWh、月份與電價版本，即時畫出級距堆疊。
- Chart.js 使用本地檔案 `app/dashboard/vendor/chart.umd.min.js`，不依賴 CDN。
- `app/main.py` 將目錄掛載到 `/static`，`/` 回傳 `index.html`。

## 專案結構

```text
dragon/
├── app/
│   ├── main.py                 # FastAPI 入口、CORS、靜態掛載、健康檢查
│   ├── config.py               # 環境變數與路徑
│   ├── database.py             # SQLAlchemy engine 與 session
│   ├── domain.py               # 城市、別名、產業、季節等領域常數
│   ├── models.py               # 六個 ORM 資料表
│   ├── schemas.py              # Pydantic 請求與回應模型
│   ├── routers/
│   │   ├── energy.py           # /energy/* 端點
│   │   └── meta.py             # /meta/* 端點
│   ├── services/
│   │   ├── cost.py             # 版本化級距電費試算
│   │   ├── trend.py            # 用電與氣候時間序列
│   │   └── usage.py            # 用電查詢、比較、年度彙總
│   └── dashboard/
│       ├── index.html          # 六張圖、篩選與試算器
│       ├── app.js              # API 呼叫、狀態與 Chart.js 繪圖
│       ├── styles.css
│       └── vendor/chart.umd.min.js
├── ingest/
│   ├── common.py               # HTTP client、CSV/JSON 解析、ingestion_runs
│   ├── load_seed.py            # 自然鍵 upsert 載入器
│   ├── taipower_usage.py       # 台電縣市工業用電 collector
│   ├── taipower_rates.py       # 台電電價 collector，支援 CSV 覆寫與 HTML 解析
│   ├── cwa_weather.py          # 中央氣象署氣候 collector
│   └── run_all.py              # 蒐集工作協調入口
├── scripts/
│   ├── generate_seed.py        # 產生決定性示範 CSV
│   ├── init_db.py              # 建表與載入種子
│   ├── verify_project.py       # 端到端驗收檢查
│   ├── backup_sync.py          # dump、restore、雲端同步、筆數驗證
│   └── failover_check.py       # 切換前的主備檢查
├── data/
│   ├── dragon.db               # 預設 SQLite 資料庫，不進版本控制
│   └── seed/                   # 用電快照、氣候與電價 CSV
├── tests/                      # API 與電費計算測試
├── docs/                       # 本專案技術文件
├── .github/workflows/ci.yml    # CI
├── requirements.txt
├── Makefile
├── .env.example
├── RUN_LOG.md                  # 本次建置的執行紀錄
└── project.md                  # 課程專題需求
```

## 資料來源與限制

- 工業用電：data.gov.tw 資料集 29935，資源檔 `https://service.taipower.com.tw/data/opendata/apply/file/d007012/001.csv`。collector 會把民國年月轉成西元、移除千分位、只保留工業列，並以城市、年月、部門去重。
- 電價：`ingest/taipower_rates.py` 支援 `TAIPOWER_RATE_TABLE` 指定的 CSV 目錄，或對台電公開頁面做最佳努力 HTML 解析；解析失敗時回退 `data/seed/`。目前種子級距是簡化示範。
- 氣候：中央氣象署開放資料 `O-A0001-001`，需要 `CWA_API_KEY`。沒有金鑰或請求失敗時回退 `data/seed/cwa_weather.csv`，因此目前圖表的氣溫與雨量是示範值。

詳見 [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md)。

## 已知限制

- 氣象與電價尚未換成官方資料；正式報告前應以台電公告與氣象署觀測替換，並標明版本與抓取日期。
- `/health` 在資料庫查詢失敗時會回傳 HTTP `503` 與 `status: "error"`、`cities: 0`，但若資料庫連線正常且為空庫（`cities: 0`）仍回傳 HTTP `200`；監控時應同時檢查狀態碼與 `cities`。
- API 沒有認證、速率限制與分頁；CORS 允許所有來源，正式環境應收斂。
- 沒有 Alembic，`create_all()` 不會處理既有欄位變更。
- PostgreSQL 驅動 `psycopg` 不在 `requirements.txt`，切換前要另外安裝。
- `scripts/backup_sync.py` 與 `scripts/failover_check.py` 的筆數驗證涵蓋五個表（`cities`、`energy_usage`、`weather_monthly`、`tariff_versions`、`tariff_tiers`），未包含 `ingestion_runs`。

## 文件

- [系統架構](docs/ARCHITECTURE.md)
- [資料庫設計](docs/DB_SCHEMA.md)
- [API 文件](docs/API.md)
- [資料來源與清洗](docs/DATA_SOURCES.md)
- [部署、備份與故障切換](docs/DEPLOYMENT_BACKUP.md)
- [專題簡報內容](docs/PRESENTATION.md)
- [技術決策紀錄](docs/DECISIONS.md)
