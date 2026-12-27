# 部署、備份與故障切換

本文件說明如何把系統從預設 SQLite 切換到 PostgreSQL、如何在 AWS RDS 建立雲端備援、如何完成至少一次完整同步，以及主庫故障時的手動切換與回復步驟。`scripts/backup_sync.py` 與 `scripts/failover_check.py` 已提供並可執行；本文件同時標出這兩個腳本目前沒有涵蓋的範圍。

## 部署形狀

| 環境 | 資料庫 | 程序 | 用途 |
|---|---|---|---|
| 本機展示 | SQLite `data/dragon.db` | `uvicorn app.main:app --reload` | 開發、教學、CI |
| 正式環境 | PostgreSQL 主庫 | 反向代理加多個 uvicorn worker | 課程展示與驗收 |
| 雲端備援 | RDS PostgreSQL warm standby | 不直接服務使用者 | 完整同步與手動切換 |

正式環境不要使用 SQLite 作為多使用者資料庫。SQLite 適合單檔展示，但沒有網路連線、角色權限、並行寫入與托管備份。`DATABASE_URL` 一旦改成 PostgreSQL，`app/database.py` 會建立對應的 engine，ORM 與 service 不需要修改。

## PostgreSQL 主庫設定

### 1. 安裝驅動

`requirements.txt` 目前沒有 PostgreSQL 驅動。使用 `postgresql+psycopg://` 時要另外安裝 psycopg 3：

```bash
pip install "psycopg[binary]"
```

若要把此依賴固定進專案，應在 `requirements.txt` 加入 `psycopg[binary]>=3.1`，再由團隊審查。不要在文件中假設它已隨現有 requirements 安裝。

### 2. 建立角色與資料庫

以本機 PostgreSQL 為例：

```bash
sudo -u postgres psql -c "CREATE ROLE dragon LOGIN PASSWORD 'change-me';"
sudo -u postgres psql -c "CREATE DATABASE dragon OWNER dragon;"
```

正式環境請使用強密碼，並透過 secret manager、環境變數或 `.pgpass` 管理，不要把密碼寫進版本控制。

### 3. 設定連線

```bash
export DATABASE_URL='postgresql+psycopg://dragon:change-me@127.0.0.1:5432/dragon'
```

若使用 RDS 或 Cloud SQL，主機名稱與 SSL 參數由平台提供，例如：

```bash
export DATABASE_URL='postgresql+psycopg://dragon:change-me@db-primary.example.internal:5432/dragon?sslmode=require'
```

`scripts/backup_sync.py` 會把 SQLAlchemy 的 `+psycopg` 後綴去掉，再呼叫 `pg_dump`、`pg_restore` 或 `psql`，所以應用程式與命令列工具可以共用同一個 `DATABASE_URL`。

### 4. 建表

目前專案沒有 Alembic。最簡單的做法是：

```bash
python scripts/init_db.py
```

這個指令會建立六個資料表並載入 `data/seed/` 的資料。正式環境若不想載入種子列，只建立空表：

```bash
python -c "from app.database import Base, engine; Base.metadata.create_all(bind=engine)"
```

`app/main.py` 的 lifespan 也會在啟動時執行 `create_all()`，但不會載入種子。兩種方式都不處理既有欄位變更；未來修改 schema 時要另外設計遷移。

### 5. 啟動服務

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 2
```

正式環境不要加 `--reload`。worker 數量要與 PostgreSQL 連線上限、反向代理與機器資源一起調整。啟動後檢查：

```bash
curl -s http://127.0.0.1:8000/health
```

預期 HTTP `200`、`database` 為 `postgresql`，且 `cities` 大於 0。若資料庫無法查詢，`/health` 會回傳 HTTP `503` 與 `status: "error"`；若要確認資料表內容，仍建議搭配實際查詢或 `failover_check.py`。

## 雲端備援選擇

本專題選擇 AWS RDS PostgreSQL 作為雲端備援，採 warm standby：主庫與備援庫是兩個獨立可寫的 PostgreSQL 執行個體，透過 `pg_dump` 與 `pg_restore` 或 `psql` 做完整同步。這樣可以明確展示課程要求的 dump、sync、restore、verify 四個步驟，也不需要假設團隊已設定串流複寫。

若平台提供 read replica，可以再升級為連續複寫。read replica 在升為主庫前不接受寫入，切換時要使用平台的 promote 指令。GCP Cloud SQL 的概念相同，只是執行個體與指令換成 Cloud SQL 的對應介面。

### 建議配置

- 主庫與備援庫使用相同 PostgreSQL 主要版本，避免 dump 與 restore 的相容性問題。
- 備援庫放在不同可用區，最好不同區域。
- 只允許應用程式與維運主機的 IP 連線，啟用 TLS。
- RDS 的自動備份與快照要開啟，但快照不能取代可攜的 dump。
- 準備一個穩定的 DNS 名稱，例如 `db.dragon.internal`，指向目前主庫。切換時改 CNAME 或更新 secret，比逐一修改應用程式設定可靠。
- 把 `DATABASE_URL` 放在 secret manager 或部署平台的環境變數，不要寫進映像檔或 Git。

## 備份與同步腳本

`scripts/backup_sync.py` 有四個子命令：

| 子命令 | 用途 | 主要參數 |
|---|---|---|
| `dump` | 匯出本機資料庫到目錄 | `--output DIR` |
| `restore` | 覆蓋本機資料庫 | `--input FILE --yes` |
| `sync` | 把備份檔同步到 S3、GCS 或一般路徑 | `--target`、`--source`、`--dry-run` |
| `verify` | 比較本機與 standby 的五表筆數 | `--standby-url URL` |

實際行為：

- `dump` 遇到 SQLite 時，若系統有 `sqlite3`，使用 `.backup` 產生一致性副本 `dragon.db`；沒有 `sqlite3` 時直接複製檔案。遇到 PostgreSQL 時呼叫 `pg_dump`，輸出 plain SQL `dragon.sql`。
- `restore` 一定要加 `--yes`。SQLite 會先 `engine.dispose()`，再覆蓋資料庫檔。PostgreSQL 會優先用 `pg_restore`，找不到時才用 `psql -f`。
- `sync` 的目標以 `s3://` 開頭時呼叫 `aws s3 sync`；以 `gs://` 開頭時優先用 `gcloud storage cp`，否則用 `gsutil cp`；其他目標使用 `rsync -av`。`--dry-run` 只印出指令、不執行外部命令，但腳本仍會先檢查對應 CLI 是否存在；缺少時直接以結束碼 2 結束。
- `verify` 比較 `cities`、`energy_usage`、`weather_monthly`、`tariff_versions`、`tariff_tiers` 五個表。`ingestion_runs` 是稽核紀錄，會隨每次擷取變動，不納入一致性比對。

`scripts/failover_check.py` 是唯讀的切換前檢查：

- 確認主庫與 standby 都可連線。
- 比較上述五個表的筆數。
- 比較 `energy_usage` 的最新年度與月份。
- 全部一致時印出 `PASS` 與下一步；不一致時印出 `FAIL` 並以非零結束碼退出。
- 不執行寫入、不 promote、不改 DNS、不呼叫 `/health` 或 API。

## 第一次完整同步

以下先示範本機 SQLite 的完整流程，再說明 PostgreSQL。SQLite 版本可以在沒有雲端帳號的環境完成一次可驗證的同步與切換演練。

### 1. 匯出本機資料庫

```bash
mkdir -p /tmp/dragon_sync
python scripts/backup_sync.py dump --output /tmp/dragon_sync
```

輸出：

```text
dumped /path/to/dragon/data/dragon.db -> /tmp/dragon_sync/dragon.db
```

### 2. 建立 standby 並還原

最簡單的演練方式是把 dump 檔當成 standby：

```bash
cp /tmp/dragon_sync/dragon.db /tmp/dragon_sync/standby.db
```

### 3. 驗證筆數

```bash
python scripts/backup_sync.py verify \
  --standby-url sqlite:////tmp/dragon_sync/standby.db
```

目前輸出：

```text
cities: local=3 standby=3 OK
energy_usage: local=135 standby=135 OK
weather_monthly: local=135 standby=135 OK
tariff_versions: local=2 standby=2 OK
tariff_tiers: local=20 standby=20 OK
PASS: local and standby row counts match
```

SQLite 的絕對路徑寫法是四個斜線：`sqlite:////tmp/...`。

### 4. 切換前檢查

```bash
python scripts/failover_check.py \
  --standby-url sqlite:////tmp/dragon_sync/standby.db
```

目前輸出：

```text
primary:  sqlite:////path/to/dragon/data/dragon.db
standby:  sqlite:////tmp/dragon_sync/standby.db
primary reachable:  True
standby reachable:  True
cities: primary=3 standby=3 OK
energy_usage: primary=135 standby=135 OK
weather_monthly: primary=135 standby=135 OK
tariff_versions: primary=2 standby=2 OK
tariff_tiers: primary=20 standby=20 OK
latest period: primary=2026-09 standby=2026-09 OK
PASS: pre-failover checks passed
next step: promote the standby and point the application at its DATABASE_URL
```

### 5. 同步到雲端

```bash
python scripts/backup_sync.py sync \
  --target s3://example-bucket/dragon/ \
  --source /tmp/dragon_sync/dragon.db \
  --dry-run
```

若主機已安裝 `aws`，`--dry-run` 會印出類似 `aws s3 sync /tmp/.../dragon.db s3://example-bucket/dragon/` 的指令。實際執行需要 `aws` CLI 與憑證；本環境沒有 `aws`，腳本會在檢查階段以 `error: required command not found: aws` 結束，所以此步驟未實際送出。實務上 `aws s3 sync` 以目錄為來源較穩定，單檔可改用 `aws s3 cp`，或先同步整個備份目錄。

### 6. PostgreSQL 版本的 dump 與 restore

```bash
export DATABASE_URL='postgresql+psycopg://dragon:change-me@db-primary.example.internal:5432/dragon?sslmode=require'

python scripts/backup_sync.py dump --output /tmp/dragon_sync
# 產出 /tmp/dragon_sync/dragon.sql
```

還原到 standby：

```bash
psql 'postgresql://dragon:change-me@db-standby.example.internal:5432/dragon?sslmode=require' \
  -f /tmp/dragon_sync/dragon.sql
```

目前 `dump` 產出的是 plain SQL。`pg_restore` 只接受 archive 格式，不能直接還原 plain SQL；`restore` 子命令會優先找 `pg_restore`，所以在 PostgreSQL 上可能失敗。正式流程請直接用 `psql -f`，或把 dump 改成 `pg_dump --format=custom` 後再使用 `pg_restore`。這是腳本目前的已知限制。

### 7. 手動補查兩個表

`verify` 與 `failover_check` 都沒有比較 `tariff_versions` 與 `ingestion_runs`。切換前至少補查：

```bash
psql "$STANDBY_URL" -Atc "select version, effective_from from tariff_versions order by effective_from desc;"
psql "$STANDBY_URL" -Atc "select count(*) from ingestion_runs;"
```

主庫也要查同樣的內容。電價版本至少要有兩筆，順序由新到舊；`ingestion_runs` 的筆數可能因最後一次 collector 而不同，差異要有合理解釋。

### 8. 記錄同步

至少記錄：同步時間、dump 檔名、主庫與備援庫端點、四個腳本檢查表加兩個手動表的筆數、最新用電期間、執行人員、驗證結果。這份紀錄不屬於 `ingestion_runs`，因為該表只記錄資料蒐集。若團隊沒有維運資料庫，可放在共用的試算表或營運文件。

## 例行備份

正式環境至少每日一次完整 dump，並保留最近數份。備份檔不要只留在應用程式主機，應上傳到物件儲存或備援庫所在區域。還原測試要定期執行，否則備份檔是否可用無法確認。

本機 SQLite 可直接使用腳本：

```bash
python scripts/backup_sync.py dump --output data/backup
```

`data/backup/` 已在 `.gitignore` 中，不會進版本控制。若要手動使用 SQLite 的 online backup：

```bash
sqlite3 data/dragon.db ".backup 'data/backup/dragon_$(date +%Y%m%d).db'"
```

## 手動切換 Runbook

以下步驟以「主庫無法使用，warm standby 已同步到某個時間點」為前提。切換期間必須停止應用程式寫入，否則備援庫會缺少最後幾筆資料。

### 事前準備

- 確認 standby 可連線，且沒有其他寫入者。
- 確認 DNS 或 secret 的切換方式。
- 確認應用程式重啟方式，例如 systemd、容器平台或反向代理 upstream。
- 確認最近一次成功同步的時間，這決定可能遺失的資料範圍。
- 先跑 `scripts/failover_check.py --standby-url ...`，確認五個表與最新期間一致。

### 切換步驟

1. 偵測與宣告
   - 檢查 `/health`、`pg_isready`、雲端監控與應用程式日誌。
   - 確認是資料庫故障，不是網路、反向代理或應用程式本身。
   - 在團隊頻道宣告進入切換程序，記錄開始時間。

2. 停止寫入
   - 將反向代理切到維護頁，或停止應用程式程序。
   - 確認沒有其他批次、collector 或管理工具正在寫入主庫。
   - 不要讓兩個應用程式同時寫入主庫與備援庫。

3. 搶救主庫最後資料
   - 若主庫仍可連線，立刻執行一次 `python scripts/backup_sync.py dump --output ...`，把最後資料帶到備援庫。
   - 若主庫完全不可用，接受回復點為最近一次成功同步，並在事件紀錄中標明。

4. 完成最後同步
   - 用最新 dump 對備援庫執行還原。SQLite 使用 `restore --input ... --yes`；PostgreSQL 使用 `psql -f`。
   - 執行 `scripts/backup_sync.py verify --standby-url ...`。
   - 執行 `scripts/failover_check.py --standby-url ...`。
   - 手動補查 `tariff_versions` 與 `ingestion_runs`。

5. 切換連線
   - 將 `DATABASE_URL` 改指向備援庫端點，或把 `db.dragon.internal` 的 CNAME 改到備援庫。
   - 若使用 RDS read replica 而不是 warm standby，先執行：

     ```bash
     aws rds promote-read-replica \
       --db-instance-identifier dragon-standby \
       --region ap-northeast-1
     ```

     等待執行個體狀態變成 `available` 後再切換。warm standby 不需要 promote。

6. 啟動與驗證
   - 以新的 `DATABASE_URL` 啟動應用程式。
   - 執行 `/health`、`/meta/cities`、`/meta/tariffs`、`/energy/usage`、`/energy/trend`、`/energy/compare`、`/energy/summary`、`/energy/weather`、`/energy/cost`。
   - 確認 Dashboard 可載入六張圖。
   - 檢查應用程式日誌沒有資料庫連線錯誤。

7. 公告與監控
   - 公告切換完成時間、目前主庫端點、可能遺失的資料範圍。
   - 持續監控錯誤率、連線數與查詢延遲。
   - 把舊主庫標記為不可寫，避免流量誤導回舊庫。

### 回復步驟

回復的判斷點是「是否已經在新主庫寫入新資料」。

#### 情況 A：尚未切換或尚未寫入新資料

- 若備援庫驗證失敗，直接取消切換，維持原主庫。
- 若已改 DNS 但應用程式尚未寫入，把 DNS 或 `DATABASE_URL` 改回原主庫，重啟並驗證。
- 不需要還原資料，但要在事件紀錄中註明切換未完成。

#### 情況 B：已在新主庫寫入資料

- 不要直接把連線指回舊主庫，否則會遺失切換後的新資料。
- 先從新主庫執行 `pg_dump` 或 `backup_sync.py dump`，保存切換後的資料。
- 若舊主庫可修復，將它重建為新的備援庫：先清空或重建資料庫，再從新主庫的 dump 還原。
- 只有在確認新主庫資料不完整且可以接受資料損失時，才考慮回到舊主庫。這個決定必須由團隊負責人明確核准。
- 若 RDS read replica 已被 promote，它已成為獨立主庫；回復不是 demote，而是重新建立複寫關係或還原一個新的備援執行個體。

#### 情況 C：切換後發現設定錯誤但資料正確

- 修正 `DATABASE_URL`、SSL 參數、DNS TTL 或安全群組。
- 重新啟動應用程式並重跑驗證。不要重複執行還原，除非確定要覆寫資料。

## 切換後驗證清單

- [ ] `GET /health` 回傳 `status: ok`，`database: postgresql`，`cities` 大於 0。
- [ ] `psql` 可連線，`select count(*) from cities` 等於 3。
- [ ] `cities` 等於 3，`energy_usage` 至少 135，`weather_monthly` 至少 135，`tariff_versions` 等於 2，`tariff_tiers` 等於 20。
- [ ] `tariff_versions` 有 2 筆，順序由新到舊；此項由手動 SQL 檢查。
- [ ] `ingestion_runs` 筆數與切換前紀錄相符，或差異有合理說明；此項由手動 SQL 檢查。
- [ ] 最新用電期間是 2026-09，沒有退回舊年度。
- [ ] `GET /meta/cities` 回傳三個城市。
- [ ] `GET /meta/tariffs` 至少回傳兩個版本，且版本順序由新到舊。
- [ ] `GET /energy/usage?city=桃園市&year=2024&month=6` 回傳 1 筆，`usage_kwh` 為 1581330202。
- [ ] `GET /energy/trend?start=2023-01&end=2026-12` 回傳 3 條序列，每條 45 點。
- [ ] `GET /energy/compare?year=2024&month=6` 回傳 3 筆，`share_pct` 合計約 100。
- [ ] `GET /energy/summary?year=2025` 回傳 3 筆。
- [ ] `GET /energy/weather?city=高雄市&start=2024-01&end=2024-12` 回傳 12 點。
- [ ] `GET /energy/cost?monthly_kwh=500000&month=7&tariff_version=2024-10-16` 的 `breakdown` 合計等於 `energy_fee`，`total_cost` 等於 `energy_fee` 加 `fixed_fee_per_month`。
- [ ] `POST /energy/cost` 與 GET 版本對相同輸入得到相同結果。
- [ ] Dashboard 首頁可載入六張圖並可切換城市、年份與月份。
- [ ] 應用程式日誌沒有 `OperationalError`、`connection refused` 或 SSL 錯誤。
- [ ] 最近一次 dump 檔存在，且可在暫存資料庫完成還原測試。
- [ ] 事件紀錄已記錄切換開始、完成、回復點與決策人。

## 已知限制

- `requirements.txt` 尚未包含 `psycopg`，正式部署前必須補上或另外安裝。
- PostgreSQL 的 `dump` 產出 plain SQL，`restore` 卻優先使用 `pg_restore`；plain SQL 應改用 `psql -f`，或把 dump 改成 custom format。
- `sync` 對單檔使用 `aws s3 sync`，實務上可能較適合 `aws s3 cp` 或同步整個目錄。
- `backup_sync.py verify` 與 `failover_check.py` 比較五個表，沒有涵蓋 `ingestion_runs`，因為那是每次擷取都會變動的稽核紀錄。
- `failover_check.py` 不檢查 `/health` 或 API，也不執行 promote 或改 DNS；切換後仍要跑手動驗證清單。
- 本文件沒有假設 RDS 的實際端點、區域、帳號或 DNS 名稱，所有範例都使用 `example.internal` 與 `ap-northeast-1` 佔位，執行時要替換。
- 雲端資料庫的開通需要組員的帳號與憑證，本環境沒有實際建立 RDS 或 Cloud SQL 執行個體。
