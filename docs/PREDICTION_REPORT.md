# 工業用電預測專案說明（資料來源 / 處理 / 模型 / 準確度與測試）

> 產生時間：2026-12-23（獨立訓練工作區之實際檢查紀錄）  
> 說明：本報告對應之訓練腳本（`scripts/prepare_data.py`、`scripts/train.py`、`scripts/predict.py`）與 `PROJECT_GUIDE.md` 位於獨立的 ML 訓練工作區，尚未納入本儲存庫；本頁保留預測方法、資料現況與評估結果供專題展示參考，視覺化結果見 `/static/ml_report.html` 與根目錄 `actual_vs_predicted_by_city.png`。

## 1. 專案目標與方法概覽

本專案採**兩段式混合架構**（不使用深度學習）：

1. **ML 預測（段一）**：依歷史用電與氣象特徵，預測各城市/年月的工業用電量（kWh）。
2. **規則引擎（段二）**：依季節與費率版本套用台電級距費率，將預測用電量換算為電費，並支援多情境試算。

對應流程（依 `PROJECT_GUIDE.md` / `README.md` / scripts）：
- `scripts/prepare_data.py`：原始資料清理與整併（產生 `data/processed/`）
- `scripts/train.py`：特徵工程 + 模型訓練/評估 + 儲存最佳模型
- `scripts/predict.py`：載入最佳模型做預測 + 電費級距試算 + 輸出 JSON

---

## 2. 資料來源

### 2.1 原始資料（預期/規格）
依 `README.md` / `PROJECT_GUIDE.md` / `scripts/prepare_data.py`，預期 `data/raw/` 應包含：

| 檔案 | 預期內容 | 關鍵欄位（規格） |
|---|---|---|
| `taipower_usage.csv` | 台電工業用電資料 | `city, year, month, sector, usage_kwh, source` |
| `completeweather.csv` | 月氣象資料（供特徵/合併） | `城市, 月份, 月均溫, 降雨量`（原始）→ 正規化後 `city, year, month, avg_temp_c, rainfall_mm` |
| `tariff_tiers.csv` | 電價級距費率表 | `version, season, customer_type, tier_no, min_kwh, max_kwh, rate_per_kwh` |

規格描述（文件）：
- `taipower_usage.csv`：135 筆，2023-01 ~ 2026-09，3 城市（桃園/台中/高雄）
- `completeweather.csv`：4,980 筆，1896-01 ~ 2026-12，6 城市（月均溫/降雨量）
- `tariff_tiers.csv`：20 筆，2 版本（`2023-04-01`、`2024-10-16`）× 2 季節 × 5 級距（最後一級 `max_kwh` 可為空/open-ended）

### 2.2 本次工作區實際觀察到的 `data/raw/`
本次檢查實際存在：

| 檔案 | 列數（本次讀取） | 欄位（本次讀取） | 備註 |
|---|---:|---|---|
| `taipower_usage.csv` | 135 | `city, year, month, sector, usage_kwh, source` | 符合預期 |
| `tariff_tiers.csv` | 20 | `version, season, customer_type, tier_no, min_kwh, max_kwh, rate_per_kwh` | 符合預期 |
| `allyears_summay.csv` | 4980 | `城市, 月份, 月均溫, 降雨量` | 欄位/規模與文件中的 `completeweather.csv` 相符，但**檔名不同**（且檔名拼字疑似 `summay`） |
| `weather_summary.csv` | 288 | `city, year, month, avg_temp_c, rainfall_mm` | 已是月彙總格式（2023-2026，6 城市）；與 `completeweather` 規格不同 |

### 2.3 其他資料/產物（本次觀察）
- `data/archive/weather_summary.csv`：存在（封存檔）
- `data/processed/`：目前為空（未產生 processed 產物）
- `models/`：不存在
- `reports/`：有 `metrics.json`、`predictions.json`（本次另新增報告檔）

---

## 3. 資料處理流程（`scripts/prepare_data.py`）

### 3.1 讀取與欄位清理
- 以 `read_csv_utf8()` 讀取 CSV（`utf-8-sig`），並去除欄位名前後空白。
- 對關鍵欄位做型別轉換與必要驗證（數值欄位、月份範圍、重複鍵等）。

### 3.2 城市名稱正規化（City Mapping）
`prepare_data.py` 內建對照（部分）：
- `桃園市 → 桃園`
- `臺中市 → 台中`
- `高雄市 → 高雄`
- `臺北市/台北市 → 台北`
- `臺南市/台南市 → 台南`
- `新北市 → 新北`

若出現未預期城市名稱會直接報錯（避免靜默髒資料）。

### 3.3 用電資料處理（`normalize_usage`）
- 必要欄位：`city, year, month, sector, usage_kwh, source`
- 處理內容：
  - 城市正規化
  - `year/month` 轉整數、`usage_kwh` 轉 float
  - 驗證：`month` 在 1~12、`usage_kwh` 無空值且 > 0
  - 驗證：`(city, year, month)` 不可重複
- 輸出排序：`city, year, month`

### 3.4 氣象資料處理（`normalize_weather`）
- 預期原始欄位（`completeweather.csv`）：`城市, 月份, 月均溫, 降雨量`
- 正規化後欄位：`city, year, month, avg_temp_c, rainfall_mm`
- 處理內容：
  - 城市正規化
  - `月份`（`YYYY-MM`）解析成年/月
  - `avg_temp_c` / `rainfall_mm` 轉 float（若轉換新增 NaN 會報錯）
  - 驗證：月份範圍、`(city, year, month)` 不重複
- 輸出排序：`city, year, month`

### 3.5 費率資料處理（`normalize_tariff`）
- 必要欄位：`version, season, customer_type, tier_no, min_kwh, max_kwh, rate_per_kwh`
- 處理內容：
  - `version` 轉字串並驗證日期格式（`YYYY-MM-DD`）
  - `season` 僅允許 `summer` / `non_summer`
  - `tier_no/min_kwh/max_kwh/rate_per_kwh` 轉數值
  - 驗證：`(version, season, tier_no)` 不重複
  - 驗證：每個 `(version, season)` 內只有最後一級可 `max_kwh` 為空（open-ended）

### 3.6 建模資料集整併（`build_modeling_dataset`）
- 以 `usage LEFT JOIN weather`，鍵：`(city, year, month)`，並要求 `validate="one_to_one"`
- 若合併後 `avg_temp_c` 或 `rainfall_mm` 有缺值，直接報錯（避免靜默缺值進模型）
- 衍生欄位：
  - `season`：6~9 月為 `summer`，其餘 `non_summer`
  - `tariff_version`：依 `(year, month)` 選擇「生效日 <= 當月月初」的最新版本；若無則回退最早版本
- 輸出：排序後的 `modeling_dataset.csv`

### 3.7 預期輸出（`data/processed/`）
`scripts/prepare_data.py` 預期產出：
- `taipower_usage.csv`
- `weather_monthly.csv`
- `tariff_tiers.csv`
- `modeling_dataset.csv`

### 3.8 本次實際執行情況（資料處理）
本次實際執行 `uv run python scripts/prepare_data.py` **失敗**：
- 原因：腳本固定讀取 `data/raw/completeweather.csv`，但目前 raw 目錄中沒有此檔名（實際為 `allyears_summay.csv` / `weather_summary.csv`）
- 錯誤：`FileNotFoundError: data\raw\completeweather.csv`

> 影響：目前工作區無法依腳本直接重建 `data/processed/`，後續 train/predict 若依賴 processed 產物也會受阻。

---

## 4. 特徵工程（`src/py_tools/features/build_features.py`）

建模前會由 `build_features()` 產生特徵（輸入需含 usage + weather + 衍生欄位）。

### 4.1 目前實作產生的特徵
- 季節/週期（時間）：
  - `month_sin = sin(2π * month / 12)`
  - `month_cos = cos(2π * month / 12)`
  - `is_summer`：月份是否在 `{6,7,8,9}`
  - `is_cny_month`：月份是否在 `{1,2}`（目前實作為固定 1、2 月）
- 氣象衍生：
  - `cdd = max(avg_temp_c - 22.0, 0)`
  - `avg_temp_c_sq = avg_temp_c^2`
- 時序特徵（依 `city` 分組、先按 `city,year,month` 排序）：
  - `lag_1`：前 1 期 `usage_kwh`
  - `lag_12`：前 12 期 `usage_kwh`
  - `rolling_mean_3`：`usage_kwh` 的 3 期 rolling mean（**目前實作為 `rolling(window=3, min_periods=1).mean()`，包含當期值**）

### 4.2 模型實際使用的特徵欄位（`src/py_tools/models/predict.py`）
訓練/預測使用的特徵欄（固定順序）：
1. `month_sin`
2. `month_cos`
3. `is_summer`
4. `is_cny_month`
5. `cdd`
6. `avg_temp_c_sq`
7. `lag_1`
8. `lag_12`
9. `rolling_mean_3`

> 注意：`scripts/train.py` 會先過濾 `train_fit = train[train["lag_12"].notna()]`，避免 lag_12 缺值進模型；預測階段則對缺值特徵以 `0.0` 補值後送入模型。

### 4.3 本次檢查發現的特徵工程風險/不一致
- `rolling_mean_3` 目前包含當期 `usage_kwh`（可能造成 target leakage），且首列不為 NaN；這與 `tests/test_features.py` 的預期不一致。
- `is_cny_month` 目前為固定 1/2 月規則；但測試預期呈現「不同年份對應不同月份」的情境，顯示規格/實作需確認。

---

## 5. 訓練與模型選擇（`scripts/train.py` / `src/py_tools/models/train.py`）

### 5.1 候選模型（均非深度學習）
`get_model_factories()` 提供四種模型：
- `seasonal_naive`（baseline）：以前一年同月（`lag_12`）作為預測
- `ridge`：`StandardScaler + Ridge(alpha=1.0)`
- `elasticnet`：`StandardScaler + ElasticNet(alpha=1.0, max_iter=2000)`
- `hist_gradient_boosting`：`HistGradientBoostingRegressor(loss="squared_error", max_depth=2, min_samples_leaf=5, l2_regularization=1.0, random_state=42, ...)`

### 5.2 資料切分方式（時間切分）
- 由 `configs/default.yaml` 的 `data.test_start` / `data.test_end` 定義測試區間
- `scripts/train.py` 以 `(year, month)` 是否落在測試區間來切分 train/test（非隨機切分）

### 5.3 評估方式與指標
- Holdout（測試區間）評估：MAE / MAPE(%) / RMSE
- 交叉驗證：`TimeSeriesSplit(n_splits=3)`（時間序列 CV）
- 指標計算（`compute_metrics`）：
  - `MAE = mean_absolute_error(y_true, y_pred)`
  - `RMSE = sqrt(mean((y_true-y_pred)^2))`
  - `MAPE = mean(abs((y_true-y_pred)/y_true)) * 100`

### 5.4 最佳模型選擇規則
- 逐一訓練候選模型後比較 holdout 指標
- **以 holdout RMSE 最小者作為最佳模型**
- 輸出：
  - `models/best_model.joblib`
  - `reports/metrics.json`（所有模型的 holdout + CV 指標）

### 5.5 設定檔（`configs/default.yaml`）重點
- 資料區間（文件/設定預設）：`train_end: 2025-12`、`test_start: 2026-01`、`test_end: 2026-09`
- 特徵參數：`cdd_base_temp_c: 22.0`、`lags: [1,12]`、`rolling_windows: [3]`
- 電費情境：`base` / `hike_5pct` / `hike_10pct`

---

## 6. 預測與電費試算流程（`scripts/predict.py` / `src/py_tools/tariff.py`）

### 6.1 預測流程
1. 讀取 `configs/default.yaml`
2. 載入 `models/best_model.joblib`
3. 載入 `data/processed/modeling_dataset.csv` 並做特徵工程
4. 依測試區間篩選目標列（2026-01~2026-09，依設定）
5. 使用模型輸出 `predicted_usage_kwh`

### 6.2 電費級距試算（規則引擎）
- 依月份判斷季節：6~9 月 `summer`，其他 `non_summer`
- 依年月選擇適用費率版本（`select_tariff_version`）
- 依 `(version, season)` 取對應級距費率
- `compute_tier_cost()`：
  - 逐級累計用電與費用
  - 支援最後一級 `max_kwh=None`（open-ended）
  - 支援 `rate_multiplier`（情境倍率）
  - 輸出 `total_cost_twd`、`avg_price_twd_per_kwh`、`tier_breakdown`

### 6.3 情境輸出
- 針對每一筆預測列，輸出多個情境（預設 3 個）：`base`、`hike_5pct`、`hike_10pct`
- `reports/predictions.json` 每筆包含：
  - `city, year, month, season, tariff_version, scenario`
  - `actual_usage_kwh, predicted_usage_kwh`
  - `total_cost_twd, avg_price_twd_per_kwh, tier_breakdown`

---

## 7. 模型準確度與測試結果

> 產生時間：2026-12-23（本次工作區實際檢查）  
> 工作目錄：`<ml-training-workspace>`

### 7.1 模型準確度（來源：`reports/metrics.json`）

| 模型 | Holdout MAE (kWh) | Holdout MAPE (%) | Holdout RMSE (kWh) | CV MAE (kWh) | CV MAPE (%) | CV RMSE (kWh) |
|---|---:|---:|---:|---:|---:|---:|
| seasonal_naive (baseline) | 46,155,533.74 | 2.85 | 58,485,949.44 | 60,986,982.63 | 3.97 | 78,417,802.67 |
| **ridge (最佳)** | **42,123,781.66** | **2.60** | **52,626,739.61** | **40,237,098.82** | **2.65** | **57,592,186.54** |
| elasticnet | 57,801,711.29 | 3.64 | 72,315,718.88 | 63,881,463.67 | 4.21 | 79,330,628.50 |
| hist_gradient_boosting | 48,061,104.13 | 2.96 | 55,058,577.02 | 70,391,155.43 | 4.56 | 84,032,021.64 |

**解讀（依現有 metrics）**：
- `ridge` 在 Holdout 與 CV 的 MAE/MAPE/RMSE 均優於其他候選模型，因此被選為最佳模型（也符合程式以 Holdout RMSE 最小選模的邏輯）。
- `elasticnet` 在本資料集上表現明顯弱於 ridge/baseline。
- `hist_gradient_boosting` 的 holdout 接近 ridge，但 CV 誤差較高，顯示泛化穩定性較弱（在目前小樣本/短時間序列下常見）。


## 8. 重現指令（文件規格；本次工作區需先修正資料檔名）

```bash
uv sync
uv run python scripts/prepare_data.py
uv run python scripts/train.py --config configs/default.yaml
uv run python scripts/predict.py --config configs/default.yaml
uv run python -m pytest tests -v
```

若要先以目前 raw 檔案做最小對接（臨時做法），可先將 `data/raw/allyears_summay.csv` 複製/改名為 `data/raw/completeweather.csv`，再執行上述流程（前提是欄位語意一致）。