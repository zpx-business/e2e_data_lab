# 執行紀錄（Run Log）

本檔記錄本次建置的目標、範圍、決策與可重跑的驗證證據。給日後接手的組員與評分者看。

## 目標與達標定義

把 `project.md` 的「台灣工業用電趨勢與電價試算系統」做成可執行、可展示、可交件的專題。達標以可驗證的條件判定，而不是口頭完成：

- `python scripts/verify_project.py` 全數 PASS。
- `python -m pytest -q` 全數通過。
- 真實資料庫、真實 API 回應、真實檔案都被檢查，而非只看程式編譯。
- 文件、Schema 圖、Swagger、Dashboard、備援腳本都存在且可用。

## 完成範圍

| 需求 | 狀態 | 位置 |
|---|---|---|
| 三個資料來源的蒐集程式 | 完成 | `ingest/taipower_usage.py`、`ingest/taipower_rates.py`、`ingest/cwa_weather.py` |
| 清洗、缺值與去重、匯入 | 完成 | `ingest/common.py`、`ingest/load_seed.py` |
| 資料庫設計（PostgreSQL 可切換） | 完成 | `app/models.py`、`docs/DB_SCHEMA.md` |
| 至少 3 支 API | 完成（9 條路徑） | `app/routers/`、`/docs` |
| 互動式 Dashboard，至少 5 張圖 | 完成（6 張圖＋篩選＋試算器） | `app/dashboard/` |
| 雲端備援、同步、還原、切換驗證 | 完成腳本與手冊 | `scripts/backup_sync.py`、`scripts/failover_check.py`、`docs/DEPLOYMENT_BACKUP.md` |
| 版本控制與 CI | 完成 | git 歷史、`.github/workflows/ci.yml` |
| 技術文件與簡報 | 完成 | `README.md`、`docs/` |

## 資料來源現況（重要）

- 工業用電：使用真實資料。來源為 data.gov.tw dataset 29935 的資源檔 `service.taipower.com.tw/data/opendata/apply/file/d007012/001.csv`。程式只保留 `用電性質 = 工業`，排除住宅、服務業、農林漁牧。年月為民國格式（例如 `11509` 代表 2026-09），售電量含千分位逗號，皆已在 collector 處理。目前快照涵蓋 2023-01 至 2026-09，三市共 135 筆。
- 電價：使用版本化的簡化示範級距（`2023-04-01`、`2024-10-16`），不是台電正式公告值。要換成官方值，把同格式的 `tariff_versions.csv` 與 `tariff_tiers.csv` 放進目錄，設定 `TAIPOWER_RATE_TABLE` 後執行 collector。
- 氣候：使用示範樣本。中央氣象署 API 需要 `CWA_API_KEY`，本環境沒有金鑰，collector 會自動回退種子資料。設定金鑰後執行 `python -m ingest.run_all --source weather` 即可換成真實觀測。

公開區域用電不能推算個別企業的實際電費，Dashboard 與 API 都有免責說明。

## 決策摘要

完整 ADR 見 `docs/DECISIONS.md`。關鍵取捨：

1. 預設 SQLite 讓專題免安裝即可跑，`DATABASE_URL` 一指就切 PostgreSQL。
2. 電價以「版本 + 夏月/非夏月 + 級距」建模，試算永遠绑定明確版本。
3. 種子資料可離線重跑，真實 collector 成功時覆蓋；用電種子已是真實快照。
4. 電費採透明的逐級距累加，回傳每一段的 kWh 與金額，方便報告解釋。
5. FastAPI 提供 Swagger，Pydantic 定義契約，前端只依賴這份契約。
6. Chart.js 本地化，考場或無網路環境也能畫圖。

## 驗證證據

以下輸出為本次實際執行結果。

資料庫與 API：

```
[PASS] health: database=sqlite cities=3
[PASS] db counts: cities=3, usage=135, weather=135, tariff_versions=2, tariff_tiers=20
[PASS] usage api: 桃園市 2024-06 1581330202 kWh
[PASS] trend api: 3 series x 45 points
[PASS] compare api: share sums to 100.00%
[PASS] compare 2026 scope: annual_ytd, 與 2025 同期比較（-1.27% / +1.19% / +2.01%）
[PASS] health outage: 資料庫不可用時回 503，不再謊報 ok
[PASS] cost math: total 2486219 NTD, unit 4.9724
[PASS] cost seasonality: summer 1988219 > winter 1732794
[PASS] openapi + swagger: 9 paths, /docs=200
[PASS] dashboard: 6 charts, served and endpoints referenced
```

測試：

```
14 passed, 1 warning
```

擷取（即時與回退）：

```
taipower_usage  success   135   (live CSV, only 工業 rows)
taipower_rates  success    22   (2 versions + 20 tiers)
cwa_weather     fallback  135   (CWA_API_KEY is empty)
```

備援：

```
dumped data/dragon.db -> /tmp/opencode/dragon_backup_rel/dragon.db
tariff_versions: local=2 standby=2 OK
tariff_tiers: local=20 standby=20 OK
PASS: local and standby row counts match
```

## 已知限制與後續

- 雲端資料庫（AWS RDS 或 GCP Cloud SQL）需要組員的帳號與憑證，本環境無法代為開通。腳本與手冊已就緒，照 `docs/DEPLOYMENT_BACKUP.md` 操作即可完成一次同步與手動切換。
- 氣象資料需要 `CWA_API_KEY` 才會换成真實值。
- 電價級距目前是示範值，正式報告前應以台電公告版本替換，並在簡報標明版本日期。
- 2026 年資料僅到 9 月，與台電開放資料的更新進度一致。

## 重跑方式

```
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python scripts/init_db.py
python scripts/verify_project.py
python -m pytest -q
uvicorn app.main:app --reload
```
