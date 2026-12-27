# 技術決策紀錄

本文件以輕量 ADR 格式記錄已採用的關鍵決策。每則包含背景、決定與後果，並指出對應的程式位置，方便後續維護者理解「為什麼這樣做」以及「代價是什麼」。狀態描述以目前版本為準。

## ADR-001 預設 SQLite，正式環境使用 PostgreSQL

### 背景

專題需要讓評審或同學在沒有資料庫管理員的情況下快速啟動，也需要符合課程對 PostgreSQL 與雲端備援的要求。若一開始就要求安裝 PostgreSQL，展示與 CI 的門檻會提高；若只做 SQLite，則無法示範正式部署與備援。

### 決定

`app/config.py` 的 `DATABASE_URL` 預設為 `sqlite:///data/dragon.db`。`app/database.py` 依 URL 建立 SQLAlchemy engine，SQLite 加上 `check_same_thread=False`，其他後端不加。正式環境把 `DATABASE_URL` 改成 `postgresql+psycopg://...`，ORM、service 與 API 不需要修改。

### 後果

- 優點：一個指令即可啟動，CI 不需要外部服務；同一組模型可切換 PostgreSQL。
- 缺點：SQLite 不支援高併發寫入，也沒有網路權限與托管備份；正式環境必須另外安裝 `psycopg`，目前 `requirements.txt` 未包含。
- 風險：SQLite 與 PostgreSQL 在型別、排序或鎖定行為仍有差異，跨庫測試不能只靠 SQLite。
- 相關文件：`docs/ARCHITECTURE.md`、`docs/DEPLOYMENT_BACKUP.md`。

## ADR-002 電價版本與級距拆成兩張表

### 背景

台電電價會隨公告調整，且同一版本包含夏月、非夏月、用戶類別與多個級距。如果把費率寫在程式常數或單一表，新公告會覆蓋舊資料，歷史試算無法重現。

### 決定

建立 `tariff_versions` 與 `tariff_tiers`。`tariff_versions.version` 是字串主鍵，保存生效日、名稱、固定費、來源與備註；`tariff_tiers` 以 `(version, season, customer_type, tier_no)` 唯一，保存級距上下界與費率。`load_tariffs()` 對版本 upsert，對級距先刪除該版本再重建。

### 後果

- 優點：每次試算都能指定版本，歷史結果可重現；新增版本不影響舊版本；級距數量可擴充。
- 缺點：多一張表與 join；載入級距時會短暫刪除並重建，正式環境要包在交易中。
- 風險：若版本識別字不統一，會產生重複版本；目前以生效日 `YYYY-MM-DD` 作為慣例。
- 相關文件：`docs/DB_SCHEMA.md`、`app/services/cost.py`。

## ADR-003 用電使用真實快照，氣候與電價保留決定性示範資料

### 背景

開放資料平台不一定能從每個網路環境連線，氣象 API 也需要金鑰。若沒有可重現的種子資料，API、Dashboard 與驗收在離線環境會失效；但若全部都是種子，專題又無法說明真實資料蒐集。台電縣市用電資料可公開下載，且不需要金鑰，因此適合優先換成真實資料。

### 決定

`ingest/taipower_usage.py` 從 data.gov.tw 資料集 29935 下載台電資源檔，只保留工業列、轉換民國年月、清除千分位後寫入 `energy_usage`。`data/seed/taipower_usage.csv` 目前就是這份真實快照，`scripts/generate_seed.py` 預設不覆寫它，只有加 `--force` 才會用合成資料重建。氣候與電價仍由 `scripts/generate_seed.py` 以固定公式產生，`source` 欄標示為示範樣本。三個 collector 都能透過 `ingest/run_all.py` 執行，失敗時可回退種子。

### 後果

- 優點：用電趨勢與縣市比較可以直接討論真實開放資料；氣候與電價在離線或無金鑰時仍能支撐圖表與試算；重跑種子不會誤刪真實用電。
- 缺點：同一資料庫混用真實與示範資料，必須靠 `source` 欄與文件標示區分；氣候與電價的圖表結論仍不能用來宣稱官方現況。
- 風險：若有人執行 `generate_seed.py --force`，會把真實用電快照換回合成資料；正式報告前應確認 `energy_usage.source` 仍是 `data.gov.tw 29935 台電各縣市用電統計（工業）`。
- 相關文件：`docs/DATA_SOURCES.md`、`ingest/taipower_usage.py`、`scripts/generate_seed.py`。

## ADR-004 電費採簡化級距模型

### 背景

台電正式電費包含基本電費、流動電費、功率因數調整、時間電價、契約容量與其他公告項目。專題目標是展示「版本化費率與級距計算」，不是重製台電帳單系統。

### 決定

`app/services/cost.py` 只做兩件事：把月度 kWh 逐段走過指定版本的級距，將每段度數乘以費率；最後加上 `fixed_fee_per_month`。季節由月份決定，6 至 9 月為夏月。回應包含每個級距的切片與金額，並附上免責說明。

### 後果

- 優點：計算透明、可逐段驗算、適合 Dashboard 橫向級距明細圖與明細表；不同版本與季節可比較。
- 缺點：結果不是實際帳單，不能直接用於企業決策；`fixed_fee_per_month` 在示範資料為 0，無法展示基本費。
- 風險：使用者可能忽略免責說明，把試算當成真實電費；簡報與 UI 必須把「假設 kWh」與「簡化級距」放在顯眼位置。
- 相關文件：`docs/API.md` 的 `/energy/cost`、`CostOut.disclaimer`。

## ADR-005 使用 FastAPI 與 Pydantic

### 背景

課程要求至少三支 API 與 Swagger 文件。團隊需要快速建立可驗證的 JSON 介面，並讓前端與文件共用同一份契約。

### 決定

使用 FastAPI 建立 router，Pydantic v2 定義 `app/schemas.py` 的請求與回應模型。FastAPI 自動產生 `/docs` 與 `/openapi.json`。同步的 SQLAlchemy session 搭配同步 `def` 端點，由 FastAPI 線上程池執行。

### 後果

- 優點：Swagger 免費、型別驗證一致、422 錯誤格式固定；response model 讓文件與實際輸出不容易漂移。
- 缺點：團隊要理解 Pydantic v2 與 FastAPI 的驗證錯誤格式；同步端點在高延遲查詢下會占用執行緒。
- 風險：沒有認證與速率限制，正式環境不能直接公開；CORS 目前允許所有來源。
- 相關文件：`app/main.py`、`app/schemas.py`、`docs/API.md`。

## ADR-006 Dashboard 採 Chart.js 單頁，不引入前端建置流程

### 背景

專題需要至少五張圖表與查詢或篩選功能。團隊時間有限，若引入 React、Vite 或後端模板，會增加建置、部署與版本相容的成本。FastAPI 已經可以掛載靜態檔案。

### 決定

在 `app/dashboard/` 放置 `index.html`、`app.js`、`styles.css` 與本地 `vendor/chart.umd.min.js`，使用 Chart.js 直接呼叫 `/energy/*` 與 `/meta/*` API。`app/main.py` 將該目錄掛載到 `/static`，`/` 回傳 `index.html`。Dashboard 已完成六張圖：年度總用電量、月度趨勢、城市占比、年增率、用電量與月均溫雙軸、電費試算級距明細圖（支援金額/占比切換、對數刻度與明細表）；另提供城市多選、起訖年份、月份篩選與電費試算器，以及獨立的 ML 預測報告頁 `/static/ml_report.html`。

### 後果

- 優點：沒有前端建置步驟，單一 FastAPI 程序即可展示；圖表與 API 同源，不需要額外 CORS 設定；Chart.js 放在本地，考場或無網路環境仍可載入。
- 缺點：狀態管理與元件重用要自己寫；複雜互動會變得難維護；六張圖的更新邏輯集中在單一 `app.js`，拆分前不容易測試個別圖表。
- 風險：Dashboard 直接依賴 API 欄位名稱，schema 改名時前端會靜默失敗；`Promise.allSettled` 只避免單一失敗拖垮全部圖表，圖表仍可能顯示舊資料。
- 相關文件：`app/dashboard/app.js`、`app/main.py`、`docs/API.md` 的「Dashboard 實際呼叫的端點」。

## ADR-007 以 ingestion_runs 作為蒐集稽核表

### 背景

資料可能來自多個來源與多次重跑。若沒有紀錄，無法回答某筆資料是何時、由哪個來源、成功與否寫入。課程也要求說明資料蒐集與清洗流程。

### 決定

建立 `ingestion_runs`，欄位包含 `source`、`started_at`、`finished_at`、`status`、`rows_written`、`message`。此表不參與業務查詢，也不與城市或電價建立外鍵。`ingest/common.py` 的 `log_run()` 在 collector 開始時插入 `running` 紀錄，正常結束時補上 `finished_at` 與 `success`；來源失敗但回退種子時由 collector 設為 `fallback`；未處理例外設為 `failed` 後重新拋出。

### 後果

- 優點：資料血緣可見；失敗與回退原因有地方記錄；不影響主要資料表的正規化；`log_run()` 每次結束都 commit，稽核列不會因後續交易回滾而消失。
- 缺點：`scripts/init_db.py`、`scripts/generate_seed.py`、`backup_sync.py` 與 `failover_check.py` 不寫入此表；它只涵蓋 collector，不是所有資料庫操作的通用日誌。
- 風險：若 collector 在建立 running 紀錄前就崩潰，仍會留下空白；`status` 沒有資料庫層的列舉約束，合法值由程式約定。
- 相關文件：`docs/DATA_SOURCES.md`、`ingest/common.py`、`app/models.py` 的 `IngestionRun`。
