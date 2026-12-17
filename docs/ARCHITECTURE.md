# 系統架構

本文件說明資料從來源進入資料庫、再由 API 與 Dashboard 呈現的完整路徑，以及本機與正式環境的拓撲差異。三個 collector、六圖 Dashboard、備份與切換腳本都已隨版本提供。

## 全貌

```mermaid
flowchart LR
    subgraph SRC["資料來源"]
        S1["data.gov.tw 29935<br/>台電縣市工業用電"]
        S2["taipower.com.tw<br/>電價公告或 CSV 覆寫"]
        S3["opendata.cwa.gov.tw<br/>O-A0001-001 氣象觀測"]
    end

    subgraph ING["蒐集與清洗 ingest/"]
        C1["taipower_usage.py"]
        C2["taipower_rates.py"]
        C3["cwa_weather.py"]
        R["run_all.py<br/>協調與摘要"]
        L["load_seed.py<br/>自然鍵 upsert"]
        G["scripts/generate_seed.py<br/>示範 CSV"]
        LOG["ingestion_runs<br/>每次執行一列"]
    end

    subgraph DATA["資料層 data/"]
        CSV["seed/*.csv"]
        DB[("SQLite data/dragon.db<br/>或 PostgreSQL")]
    end

    subgraph APP["應用層 app/"]
        API["FastAPI<br/>routers + services"]
        SCH["Pydantic schemas"]
        DOC["Swagger /docs"]
    end

    subgraph UI["展示層"]
        DASH["app/dashboard<br/>Chart.js 六張圖"]
    end

    subgraph OPS["備援與維運"]
        BK["scripts/backup_sync.py<br/>dump / sync / verify"]
        STBY[("本機或雲端 standby")]
        FC["scripts/failover_check.py<br/>切換前檢查"]
        CUT["手動切換<br/>DATABASE_URL 或 DNS"]
    end

    S1 --> C1
    S2 --> C2
    S3 --> C3
    R --> C1
    R --> C2
    R --> C3
    C1 --> L
    C2 --> L
    C3 --> L
    C1 --> LOG
    C2 --> LOG
    C3 --> LOG
    G --> CSV
    CSV --> L
    CSV -.-> C1
    CSV -.-> C2
    CSV -.-> C3
    L --> DB
    DB --> API
    API --> SCH
    API --> DOC
    API --> DASH
    DB --> BK
    BK --> STBY
    DB --> FC
    STBY --> FC
    FC --> CUT
    CUT --> API
```

## 三種資料入口

第一種是 `scripts/generate_seed.py`，它產生決定性的示範 CSV。用電 CSV 只有在 `--force` 時才會覆寫，預設保留目前真實快照；氣候與電價 CSV 每次都會重建。

第二種是 `ingest/load_seed.py`，它把 CSV 以自然鍵 upsert 進資料庫。用電以 `(city_id, year, month, sector)` 比對，氣候以 `(city_id, year, month)` 比對，電價版本以 `version` 比對，級距則先刪除該版本再重建。

第三種是三個 collector。`ingest/run_all.py` 依 `--source` 呼叫 collector，collector 透過 `ingest/common.py` 的 `log_run()` 在 `ingestion_runs` 建立一列，開始時是 `running`，結束時更新 `status`、`rows_written` 與 `message`。成功時狀態為 `success`；來源失敗但回退種子時為 `fallback`；未處理的例外為 `failed`，並重新拋出。

## 分層職責

| 層次 | 主要檔案 | 職責 |
|---|---|---|
| 入口與組裝 | `app/main.py` | 建立 FastAPI 實例、設定 CORS、掛載 `/static`、註冊 router、提供 `/health` 與 `/` |
| 設定 | `app/config.py` | 讀取 `.env`，決定 `DATABASE_URL`、種子目錄、Dashboard 目錄、氣象 API 設定與請求逾時 |
| HTTP 介面 | `app/routers/energy.py`、`app/routers/meta.py` | 解析查詢參數、呼叫 service、將領域例外轉成 404 或 422 |
| 契約 | `app/schemas.py` | Pydantic 請求與回應模型，同時驅動 Swagger 範例與 FastAPI 驗證 |
| 領域知識 | `app/domain.py` | 三個城市、別名、產業、季節、年度範圍、期間字串正規化 |
| 商業邏輯 | `app/services/usage.py`、`trend.py`、`cost.py` | SQL 查詢、彙總、年增率、時間序列、級距電費計算 |
| 持久化 | `app/database.py`、`app/models.py` | SQLAlchemy engine、session 工廠、六個 ORM 模型 |
| 資料進入點 | `ingest/`、`scripts/init_db.py` | HTTP 取得、欄位清洗、自然鍵 upsert、建表與種子載入 |
| 展示 | `app/dashboard/` | 靜態 HTML、JavaScript、本地 Chart.js，直接呼叫同一組 API |
| 驗收與維運 | `scripts/verify_project.py`、`backup_sync.py`、`failover_check.py` | 端到端驗收、備份同步、切換前主備檢查 |

Router 不直接寫 SQL，Service 不處理 HTTP 狀態碼。這個切分讓 `usage`、`trend`、`cost` 的計算可以在 `scripts/verify_project.py` 與 `tests/` 中重複檢查，也讓 Swagger 的 request 與 response schema 保持單一來源。

## 請求流程

以 `GET /energy/compare?year=2024&month=6` 為例：

1. FastAPI 依 `app/schemas.py` 與 Query 宣告驗證參數，`year` 必須介於 2023 與 2026，`month` 必須介於 1 與 12。
2. `app/routers/energy.py` 的 `_cities()` 呼叫 `domain.resolve_cities()`，把名稱、別名或代碼轉成城市物件；若全部無法辨識，回傳 422。
3. `usage_service.compare_cities()` 以聚合查詢取得當年和前一年同月的各城市用電量。
4. Service 計算占比與年增率，依用電量由大到小排序，回傳 `CompareOut`。
5. FastAPI 以 Pydantic 模型序列化 JSON。資料庫連線由 `get_db()` 在請求結束時關閉。

`POST /energy/cost` 多一層請求 body 驗證。`CostRequest.city` 只作為情境標註，不參與費率計算；費率只由 `monthly_kwh`、`month`、`tariff_version`、`customer_type` 決定。

## 技術選擇與理由

| 選擇 | 理由 | 代價 |
|---|---|---|
| FastAPI | 同步函式端點可直接使用 SQLAlchemy，Pydantic 驗證與 OpenAPI 自動生成，`/docs` 即為課程要求的 Swagger | 團隊需要理解 Pydantic v2 與 FastAPI 的 422 錯誤格式 |
| SQLAlchemy 2.0 | 同一組模型可跑 SQLite 與 PostgreSQL，`Mapped` 型別讓 schema 與程式一致 | 目前沒有 Alembic，schema 變更需重建或手動遷移 |
| SQLite 預設 | 免安裝、單檔、適合展示與 CI，`data/dragon.db` 可直接刪除重建 | 不適合高併發寫入，也沒有內建備援 |
| PostgreSQL 正式 | 支援併發、權限、備份與雲端托管，`DATABASE_URL` 切換即可 | 需要額外驅動 `psycopg` 與連線管理 |
| CSV 種子加 collector | 先讓 API、試算與展示可重現，再以真實來源覆寫；來源失敗仍可展示 | 示範數字不能當成官方統計，必須靠 `source` 欄與文件清楚標示 |
| 版本化電價 | 重現歷史試算，避免新費率覆蓋舊結果 | 多一張表與一次 join，寫入時要維護版本與級距 |
| Chart.js 單頁 | 不需要前端建置流程，FastAPI 靜態掛載即可展示，本地檔案可離線使用 | 複雜互動與大型資料集需要自行管理狀態 |
| 同步 SQLAlchemy session | 請求層簡單，除錯容易，與同步 service 函式一致 | 高延遲查詢會占用執行緒，正式環境需調整 worker 數與連線池 |
| `httpx` 加 `BeautifulSoup` | 同時處理 CSV、JSON API 與 HTML 表格，逾時與 User-Agent 集中管理 | 台電頁面改版時 HTML 解析會失效，只能回退種子 |

## 本機拓撲

```text
瀏覽器
  |
  v
uvicorn app.main:app --reload  (單一程序)
  |
  +--> FastAPI routers --> services --> SQLAlchemy --> data/dragon.db
  |
  +--> /static 與 / --> app/dashboard/
  |
  +--> /docs 與 /openapi.json
  |
  +--> /health
```

本機不需要外部資料庫。`python scripts/init_db.py` 先呼叫 `Base.metadata.create_all()`，再以 `load_all()` 載入三個城市、目前 135 筆月度用電、135 筆月度氣候、2 個電價版本與 20 筆級距。FastAPI 的 lifespan 也會執行 `create_all()`，因此空資料庫在第一次啟動時會自動建表，但不會自動載入種子。

SQLite 連線使用 `check_same_thread=False`，並開啟 `pool_pre_ping`。這適合展示，不代表 SQLite 能支撐多 worker 同時寫入。正式環境應切換 PostgreSQL。

## 正式環境拓撲

```text
使用者
  |
  v
反向代理與 TLS
  |
  v
uvicorn workers (app.main:app)
  |
  +--> FastAPI --> services --> SQLAlchemy --> PostgreSQL 主庫
  |
  +--> 靜態 Dashboard
  |
  +--> /docs

PostgreSQL 主庫
  |
  +--> scripts/backup_sync.py dump
  |
  +--> scripts/backup_sync.py sync 到物件儲存
  |
  +--> 還原到雲端 standby
          |
          +--> scripts/failover_check.py 比對筆數與最新期間
          |
          +--> 手動切換 DATABASE_URL 或 DNS
```

正式環境把 `DATABASE_URL` 指向 PostgreSQL，例如 `postgresql+psycopg://dragon:...@db-primary:5432/dragon`。`app/database.py` 會因為 URL 不以 `sqlite` 開頭而不傳 `check_same_thread`，其餘 ORM 與 service 不需要修改。`/health` 會把 `database` 回報為 `postgresql`。

反向代理負責 TLS、壓縮與靜態檔案快取。uvicorn 以多 worker 執行時，每個 worker 各自建立連線池；連線數上限要與 PostgreSQL 的 `max_connections` 一起規劃。目前專案沒有資料庫遷移工具，正式環境的 schema 建立仍使用 `scripts/init_db.py` 或等價的 `create_all`，變更欄位時要另外安排遷移。

## 備份與故障切換的位置

備份與切換不在請求路徑上，而是資料庫的側向維運：

- `scripts/backup_sync.py dump` 依 `DATABASE_URL` 決定備份方式。SQLite 有 `sqlite3` 時使用 `.backup`，否則直接複製檔案；PostgreSQL 使用 `pg_dump` 輸出 plain SQL 到 `dragon.sql`。
- `scripts/backup_sync.py restore` 會先要求 `--yes`。SQLite 直接覆蓋資料庫檔；PostgreSQL 會優先用 `pg_restore`，沒有時才用 `psql -f`。由於 dump 是 plain SQL，實務上應以 `psql -f` 還原，這是目前腳本的已知限制。
- `scripts/backup_sync.py sync` 支援 `s3://`、`gs://` 與一般路徑。S3 使用 `aws s3 sync`，GCS 使用 `gcloud storage cp` 或 `gsutil cp`，一般路徑使用 `rsync -av`；`--dry-run` 只印出指令，不執行外部命令，但腳本仍會先檢查對應 CLI 是否存在。
- `scripts/backup_sync.py verify` 逐表比較主庫與 standby 的筆數，涵蓋 `cities`、`energy_usage`、`weather_monthly`、`tariff_versions`、`tariff_tiers` 五表。`ingestion_runs` 是會隨擷取變動的稽核紀錄，不納入比對。
- `scripts/failover_check.py` 是唯讀的切換前檢查。它確認主庫與 standby 都可連線、五個表的筆數一致、`energy_usage` 的最新年月一致，通過後提示下一步是 promote 或切換 `DATABASE_URL`。它不檢查 `/health` 或 API，也不執行任何寫入。
- 這兩個腳本不寫入 `ingestion_runs`，因為該表記錄的是資料蒐集，不是資料庫備份。備份結果應寫入獨立的維運日誌或雲端作業紀錄。
- 手動切換的完整步驟、回復方式與驗證清單見 [DEPLOYMENT_BACKUP.md](DEPLOYMENT_BACKUP.md)。

## 邊界與已知限制

- 沒有使用者認證與授權，所有 API 都是公開讀取，`POST /energy/cost` 也不寫入資料庫。
- CORS 目前允許所有來源，正式環境應改成明確的前端網域。
- `/health` 即使資料庫查詢失敗也會回傳 `status: ok`，並以 `cities: 0` 表示查詢失敗或空庫；監控時不能只看 HTTP 200，還要檢查 `cities` 與 `database`。
- `Base.metadata.create_all()` 不會處理欄位變更，也沒有版本化遷移。
- 用電是台電縣市工業聚合資料，不能推論個別企業；氣候與電價目前是示範資料。
- Dashboard 頁首目前仍寫「示範樣本種子資料」，與實際用電來源不一致；資料性質應以資料庫 `source` 欄為準。
- `ingestion_runs` 沒有資料庫層的列舉約束，`status` 的合法值由 `log_run()` 與 collector 約定。
