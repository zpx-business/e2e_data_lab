# API 文件

FastAPI 服務預設在 `http://127.0.0.1:8000`。所有端點回傳 JSON，`POST /energy/cost` 接受 JSON body。互動式 Swagger 位於 `/docs`，OpenAPI 描述檔位於 `/openapi.json`。本文範例以目前資料庫實際執行取得：用電是 data.gov.tw 29935 的真實快照，氣候與電價是示範資料。

## 共同慣例

- 城市參數 `city` 接受正式名稱、別名或代碼，例如 `桃園市`、`桃園`、`TYN`。多個城市以逗號分隔，例如 `TYN,KHH`。
- 城市名稱中的「台」與「臺」會先正規化，因此 `台中市` 與 `臺中市` 等價。
- 若 `city` 完全無法辨識，回傳 422。若逗號清單中只有部分無法辨識，無法辨識的部分會被忽略，回應只包含可辨識城市；除錯時要特別注意。
- 期間參數 `start`、`end` 接受 `YYYY` 或 `YYYY-MM`。`start` 只給年度時從該年 1 月開始；`end` 只給年度時涵蓋該年 12 月。
- 用電量單位為 kWh，電費單位為新台幣元。用電量、金額與占比四捨五入到小數點後 2 位，平均單價四捨五入到小數點後 4 位。
- 錯誤回應使用 FastAPI 標準格式。業務邏輯錯誤的 `detail` 是字串；查詢參數或 body 驗證錯誤的 `detail` 是陣列。
- API 沒有分頁。`/energy/usage` 在無篩選時會回傳全部符合條件的資料列，目前為 135 筆。
- CORS 目前允許所有來源、方法與標頭。正式部署應收斂到實際前端網域。

## 健康檢查

### GET /health

回傳服務狀態、目前使用的資料庫後端與城市筆數。

| 參數 | 位置 | 必填 | 說明 |
|---|---|---|---|
| 無 | | | |

```bash
curl http://127.0.0.1:8000/health
```

```json
{
  "status": "ok",
  "database": "sqlite",
  "cities": 3
}
```

`database` 只看 `DATABASE_URL` 是否以 `postgresql` 開頭，因此可能出現 `sqlite` 或 `postgresql`。若使用 `postgres://` 這種沒有 `postgresql` 前綴的 URL，會誤報為 `sqlite`。`cities` 是對 `cities` 表執行 `count` 的結果。查詢失敗時程式會捕捉例外並回傳 HTTP `503` 與 `{"status": "error", "database": "<backend>", "cities": 0}`；若查詢成功但為空庫（`cities` 為 0），HTTP 狀態仍為 `200`，因此監控時建議同時檢查狀態碼與 `cities` 是否大於 0。

## 中繼資料

### GET /meta/cities

回傳 `domain.CITIES` 的三個城市，不查資料庫。

```bash
curl http://127.0.0.1:8000/meta/cities
```

```json
{
  "cities": [
    {
      "code": "TYN",
      "name": "桃園市",
      "region": "北部"
    },
    {
      "code": "TXG",
      "name": "臺中市",
      "region": "中部"
    },
    {
      "code": "KHH",
      "name": "高雄市",
      "region": "南部"
    }
  ]
}
```

### GET /meta/tariffs

回傳資料庫中的電價版本，依 `effective_from` 由新到舊排序。若資料庫尚未載入任何版本，回傳空陣列。

```bash
curl http://127.0.0.1:8000/meta/tariffs
```

```json
{
  "versions": [
    {
      "version": "2024-10-16",
      "effective_from": "2024-10-16",
      "name": "示範工業電價（2024-10-16 版）",
      "fixed_fee_per_month": 0.0,
      "source_url": "https://www.taipower.com.tw/",
      "notes": "簡化示範級距，非台電正式公告；請以 ingest/taipower_rates.py 載入官方電價表。"
    },
    {
      "version": "2023-04-01",
      "effective_from": "2023-04-01",
      "name": "示範工業電價（2023-04-01 版）",
      "fixed_fee_per_month": 0.0,
      "source_url": "https://www.taipower.com.tw/",
      "notes": "簡化示範級距，非台電正式公告；請以 ingest/taipower_rates.py 載入官方電價表。"
    }
  ]
}
```

## 用電查詢

### GET /energy/usage

查詢城市、年度、月份的工業用電明細。

| 參數 | 必填 | 型別 | 預設 | 說明 |
|---|---|---|---|---|
| `city` | 否 | string | 全部 | 名稱、別名或代碼，可逗號分隔 |
| `year` | 否 | integer | 無 | 2023 至 2026 |
| `month` | 否 | integer | 無 | 1 至 12 |
| `sector` | 否 | string | `工業` | 部門 |

```bash
curl -G http://127.0.0.1:8000/energy/usage \
  --data-urlencode "city=桃園市" \
  -d "year=2024" \
  -d "month=6"
```

```json
{
  "count": 1,
  "data": [
    {
      "city": "桃園市",
      "city_code": "TYN",
      "year": 2024,
      "month": 6,
      "sector": "工業",
      "usage_kwh": 1581330202.0,
      "source": "data.gov.tw 29935 台電各縣市用電統計（工業）"
    }
  ]
}
```

結果依城市代碼、年度、月份排序。`count` 是本次回傳筆數，不是資料庫總筆數。若 `sector` 指定不存在的部門，回應為 `count: 0` 與空陣列，不會回傳 404。

### GET /energy/trend

回傳每個城市的月度用電序列。沒有資料的城市不會出現在 `series` 中。

| 參數 | 必填 | 型別 | 預設 | 說明 |
|---|---|---|---|---|
| `city` | 否 | string | 全部 | 名稱、別名或代碼，可逗號分隔 |
| `start` | 否 | string | 無 | `YYYY` 或 `YYYY-MM` |
| `end` | 否 | string | 無 | `YYYY` 或 `YYYY-MM` |
| `sector` | 否 | string | `工業` | 部門 |

```bash
curl -G http://127.0.0.1:8000/energy/trend \
  --data-urlencode "city=TYN" \
  -d "start=2024-01" \
  -d "end=2024-03"
```

```json
{
  "metric": "usage_kwh",
  "start": "2024-01",
  "end": "2024-03",
  "series": [
    {
      "city": "桃園市",
      "city_code": "TYN",
      "points": [
        {
          "year": 2024,
          "month": 1,
          "label": "2024-01",
          "value": 1521410190.0
        },
        {
          "year": 2024,
          "month": 2,
          "label": "2024-02",
          "value": 1264306085.0
        },
        {
          "year": 2024,
          "month": 3,
          "label": "2024-03",
          "value": 1550807965.0
        }
      ]
    }
  ]
}
```

`metric` 固定為 `usage_kwh`。`value` 與 `usage_kwh` 相同，單位 kWh。`label` 是 `YYYY-MM` 字串，方便前端直接當類別軸。不給 `start` 或 `end` 時，回應中的同名欄位是 `null`，序列包含資料庫中所有月份；目前三城市各有 45 點。

### GET /energy/compare

比較同年度或同年度同月的城市用電量、占比與年增率。`year` 省略時使用資料庫中最大的年度。

| 參數 | 必填 | 型別 | 預設 | 說明 |
|---|---|---|---|---|
| `year` | 否 | integer | 最新年度 | 2023 至 2026 |
| `month` | 否 | integer | 無 | 1 至 12；省略時比較全年 |
| `city` | 否 | string | 全部 | 名稱、別名或代碼，可逗號分隔 |
| `sector` | 否 | string | `工業` | 部門 |

```bash
curl "http://127.0.0.1:8000/energy/compare?year=2024&month=6"
```

```json
{
  "year": 2024,
  "month": 6,
  "scope": "monthly",
  "items": [
    {
      "city": "臺中市",
      "city_code": "TXG",
      "usage_kwh": 1789378573.0,
      "share_pct": 36.45,
      "yoy_pct": 0.44
    },
    {
      "city": "桃園市",
      "city_code": "TYN",
      "usage_kwh": 1581330202.0,
      "share_pct": 32.21,
      "yoy_pct": 1.03
    },
    {
      "city": "高雄市",
      "city_code": "KHH",
      "usage_kwh": 1538882724.0,
      "share_pct": 31.34,
      "yoy_pct": 2.73
    }
  ]
}
```

`scope` 在有 `month` 時為 `monthly`；省略 `month` 且該年 12 個月都有資料時為 `annual`，只涵蓋部分月份時為 `annual_ytd`。`share_pct` 是該城市占本次查詢城市合計的百分比。`yoy_pct` 是與前一年同期比較的百分比；前一年沒有資料或合計為 0 時為 `null`。`items` 依用電量由大到小排序。

省略 `year` 時會用最新年度 2026，目前只有 1 至 9 月。省略 `month` 時，`annual_ytd` 會拿 2026 年 1 至 9 月與 2025 年 1 至 9 月相比，不是與 2025 年全年相比：

```json
{
  "year": 2026,
  "month": null,
  "scope": "annual_ytd",
  "items": [
    {
      "city": "臺中市",
      "city_code": "TXG",
      "usage_kwh": 16182730786.0,
      "share_pct": 36.08,
      "yoy_pct": -1.27
    }
  ]
}
```

若要完整年度比較，指定 2023 至 2025 年；若要比單月，指定 `month`。

### GET /energy/summary

回傳年度總用電量、月平均與占比。`year` 省略時使用最新年度。

| 參數 | 必填 | 型別 | 預設 | 說明 |
|---|---|---|---|---|
| `year` | 否 | integer | 最新年度 | 2023 至 2026 |
| `city` | 否 | string | 全部 | 名稱、別名或代碼，可逗號分隔 |
| `sector` | 否 | string | `工業` | 部門 |

```bash
curl "http://127.0.0.1:8000/energy/summary?year=2025"
```

```json
{
  "year": 2025,
  "items": [
    {
      "city": "臺中市",
      "city_code": "TXG",
      "total_kwh": 21470952071.0,
      "avg_monthly_kwh": 1789246005.92,
      "share_pct": 36.47
    },
    {
      "city": "桃園市",
      "city_code": "TYN",
      "total_kwh": 18852840363.0,
      "avg_monthly_kwh": 1571070030.25,
      "share_pct": 32.03
    },
    {
      "city": "高雄市",
      "city_code": "KHH",
      "total_kwh": 18543504854.0,
      "avg_monthly_kwh": 1545292071.17,
      "share_pct": 31.5
    }
  ]
}
```

`avg_monthly_kwh` 以該年度實際有資料的月份數計算。2025 年有 12 個月，除以 12；2026 年目前只有 9 個月，除以 9，所以仍是可比較的月均量，但不代表完整年度。

## 氣候

### GET /energy/weather

回傳城市月度平均氣溫與雨量。目前資料庫中的氣候是示範樣本。

| 參數 | 必填 | 型別 | 預設 | 說明 |
|---|---|---|---|---|
| `city` | 否 | string | 全部 | 名稱、別名或代碼，可逗號分隔 |
| `start` | 否 | string | 無 | `YYYY` 或 `YYYY-MM` |
| `end` | 否 | string | 無 | `YYYY` 或 `YYYY-MM` |

```bash
curl -G http://127.0.0.1:8000/energy/weather \
  --data-urlencode "city=KHH" \
  -d "start=2024-01" \
  -d "end=2024-02"
```

```json
{
  "start": "2024-01",
  "end": "2024-02",
  "series": [
    {
      "city": "高雄市",
      "city_code": "KHH",
      "points": [
        {
          "year": 2024,
          "month": 1,
          "label": "2024-01",
          "avg_temp_c": 20.8,
          "rainfall_mm": 120.4
        },
        {
          "year": 2024,
          "month": 2,
          "label": "2024-02",
          "avg_temp_c": 21.1,
          "rainfall_mm": 121.1
        }
      ]
    }
  ]
}
```

`rainfall_mm` 可能是 `null`。沒有資料的城市不會出現在 `series`。不給期間時，三城市各回傳 45 點。

## 電費試算

### GET /energy/cost

以查詢參數試算單月電費。電價版本省略時使用最新生效版本；季節由 `month` 決定，6 至 9 月為 `summer`，其餘為 `non_summer`。

| 參數 | 必填 | 型別 | 預設 | 說明 |
|---|---|---|---|---|
| `monthly_kwh` | 是 | float | 無 | 單月用電量，必須大於 0 |
| `month` | 否 | integer | `7` | 1 至 12，用於決定季節 |
| `tariff_version` | 否 | string | 最新版 | 例如 `2024-10-16` |
| `customer_type` | 否 | string | `工業低壓` | 費率表的用戶類別 |

```bash
curl "http://127.0.0.1:8000/energy/cost?monthly_kwh=500&month=7&tariff_version=2024-10-16"
```

```json
{
  "tariff_version": "2024-10-16",
  "effective_from": "2024-10-16",
  "season": "summer",
  "customer_type": "工業低壓",
  "monthly_kwh": 500.0,
  "fixed_fee_per_month": 0.0,
  "energy_fee": 1208.8,
  "total_cost": 1208.8,
  "effective_unit_price": 2.4176,
  "breakdown": [
    {
      "tier_no": 1,
      "min_kwh": 0.0,
      "max_kwh": 330.0,
      "rate_per_kwh": 2.2,
      "kwh_in_tier": 330.0,
      "cost": 726.0
    },
    {
      "tier_no": 2,
      "min_kwh": 330.0,
      "max_kwh": 700.0,
      "rate_per_kwh": 2.84,
      "kwh_in_tier": 170.0,
      "cost": 482.8
    }
  ],
  "disclaimer": "此試算使用系統內的簡化級距表，僅供示範與趨勢比較；實際電費以台電當期公告之電價表、基本電費、功率因數與時間電價為準。"
}
```

`breakdown` 只列出實際有用電的級距。`energy_fee` 是各級距金額合計，`total_cost` 是 `energy_fee` 加 `fixed_fee_per_month`，`effective_unit_price` 是 `total_cost / monthly_kwh`。

### POST /energy/cost

與 GET 版本計算邏輯相同，但接受 JSON body，適合前端表單或較長的參數。

| 欄位 | 必填 | 型別 | 預設 | 說明 |
|---|---|---|---|---|
| `monthly_kwh` | 是 | float | 無 | 必須大於 0 |
| `month` | 否 | integer | `7` | 1 至 12 |
| `city` | 否 | string | `null` | 僅作情境標註，不影響費率 |
| `tariff_version` | 否 | string | 最新版 | 版本識別字 |
| `customer_type` | 否 | string | `工業低壓` | 用戶類別 |

```bash
curl -X POST http://127.0.0.1:8000/energy/cost \
  -H "Content-Type: application/json" \
  -d '{"monthly_kwh":1500,"month":1,"tariff_version":"2023-04-01"}'
```

```json
{
  "tariff_version": "2023-04-01",
  "effective_from": "2023-04-01",
  "season": "non_summer",
  "customer_type": "工業低壓",
  "monthly_kwh": 1500.0,
  "fixed_fee_per_month": 0.0,
  "energy_fee": 3840.0,
  "total_cost": 3840.0,
  "effective_unit_price": 2.56,
  "breakdown": [
    {
      "tier_no": 1,
      "min_kwh": 0.0,
      "max_kwh": 330.0,
      "rate_per_kwh": 1.85,
      "kwh_in_tier": 330.0,
      "cost": 610.5
    },
    {
      "tier_no": 2,
      "min_kwh": 330.0,
      "max_kwh": 700.0,
      "rate_per_kwh": 2.35,
      "kwh_in_tier": 370.0,
      "cost": 869.5
    },
    {
      "tier_no": 3,
      "min_kwh": 700.0,
      "max_kwh": 1500.0,
      "rate_per_kwh": 2.95,
      "kwh_in_tier": 800.0,
      "cost": 2360.0
    }
  ],
  "disclaimer": "此試算使用系統內的簡化級距表，僅供示範與趨勢比較；實際電費以台電當期公告之電價表、基本電費、功率因數與時間電價為準。"
}
```

`city` 只會被 Pydantic 接受，service 不會使用它。若需要把城市帶入費率或基本電費，必須先擴充 tariff schema 與 `simulate_cost()`。

## 錯誤碼

| 狀態碼 | 情境 | 範例回應 |
|---|---|---|
| 200 | 成功 | 見各端點範例 |
| 404 | 指定的電價版本不存在 | `{"detail": "unknown tariff version 'nope'"}` |
| 404 | 指定版本、季節、用戶類別沒有級距 | `{"detail": "no tiers for version=... season=... customer_type=..."}` |
| 404 | 未給 `year` 且資料庫沒有用電資料 | `{"detail": "no usage data loaded"}` |
| 422 | 城市完全無法辨識 | `{"detail": "unknown city filter: '火星市'"}` |
| 422 | 期間格式錯誤或月份非法 | `{"detail": "invalid month in '2024-13'"}` |
| 422 | 期間格式不是 `YYYY` 或 `YYYY-MM` | `{"detail": "invalid period 'abc', expected YYYY or YYYY-MM"}` |
| 422 | 查詢參數或 body 未通過型別與範圍驗證 | FastAPI 標準驗證陣列，見下例 |
| 500 | 未預期的伺服器錯誤 | 由 FastAPI 回傳，內容不固定 |

查詢參數驗證錯誤的 `detail` 是陣列，例如 `year=2022`：

```json
{
  "detail": [
    {
      "type": "greater_than_equal",
      "loc": ["query", "year"],
      "msg": "Input should be greater than or equal to 2023",
      "input": "2022",
      "ctx": {
        "ge": 2023
      }
    }
  ]
}
```

`monthly_kwh=0`、`month=13` 等情況會由 FastAPI 的 `gt`、`ge`、`le` 驗證先回 422。Service 內另外有 `monthly_kwh must be positive` 與 `month must be 1..12` 的防禦檢查，但正常 HTTP 請求會先被參數驗證攔下。`customer_type` 若不存在，會走到「沒有級距」的 404。

## Swagger 與 OpenAPI

- `/docs` 是 Swagger UI，可直接在瀏覽器送出請求。
- `/openapi.json` 是機器可讀的 OpenAPI 描述，適合產生客戶端或做契約測試。
- 目前 OpenAPI 有 9 條路徑，所有 router 的 `response_model` 都來自 `app/schemas.py`，因此 Swagger 顯示的欄位與實際回應一致。
- `POST /energy/cost` 的 body schema 是 `CostRequest`，GET 版本的參數是 Query，兩者回應同為 `CostOut`。
- `/` 不是 API 端點，不包含在 OpenAPI schema 中；它會回傳 Dashboard 首頁。

## Dashboard 實際呼叫的端點

`app/dashboard/app.js` 使用以下組合：

| 用途 | 端點 |
|---|---|
| 城市清單 | `GET /meta/cities` |
| 電價版本 | `GET /meta/tariffs` |
| 月度趨勢 | `GET /energy/trend`，帶入選取城市與起訖年月 |
| 氣候雙軸 | `GET /energy/weather`，期間與趨勢相同 |
| 年度總量 | `GET /energy/summary`，`year` 為結束年份 |
| 占比與年增率 | `GET /energy/compare`，`year` 為結束年份，有選月份時帶 `month` |
| 電費試算 | `GET /energy/cost`，帶入 kWh、月份與版本 |

Dashboard 沒有直接呼叫 `/energy/usage`；用電明細仍可用 Swagger 或 curl 查詢。前端在城市或年份變更後以 300 毫秒 debounce 重新查詢，四個資料端點以 `Promise.allSettled` 並行送出，單一失敗不會讓其他圖表全部空白。
