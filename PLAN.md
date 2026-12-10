# PLAN.md — 校園停車場智慧查詢網站與狀態模擬器全端架構規劃

## 1. 專案願景與現況盤點

### 1.1 核心目標
打造一個「校園停車場智慧查詢網站」，讓校內師生與訪客能即時查詢各停車場剩餘車位、車位類型（一般、無障礙、電動車充電、教職員專用）、各區平面圖與歷史尖峰趨勢。  
在缺乏真實路側攝影機／車牌辨識設備的情況下，系統內建一套高擬真、可調控的**「停車場狀態模擬器（Parking State Simulator）」**作為後端虛擬感測資料來源，並設計標準化資料寫入介面，確保未來可無縫對接真實攝影機推流或 IoT 閘道器。

### 1.2 現有專案基礎
目前工作區 (`flask_db/`) 已具備基礎 Flask 結構：
- `app.py`：Flask + Flask-SQLAlchemy（原範例為簡易部落格 CRUD）
- `requirements.txt`：`Flask>=3.0.0`、`Flask-SQLAlchemy>=3.1.0`
- `templates/`：Jinja2 + Bootstrap 5 基礎版型
- `instance/`：SQLite 資料庫存放目錄

**重構策略**：保留輕量化 Flask + SQLite + Bootstrap 5 技術棧，將單檔 `app.py` 逐步重構為 Application Factory 與 Blueprint 模組化結構，確保程式可測試性與可維護性。

---

## 2. 全端系統架構圖

```mermaid
flowchart TB
    subgraph Client["前端展示與互動層 (Browser)"]
        UI1["全校停車場總覽儀表板<br/>(剩餘車位 / 壅塞燈號 / 篩選)"]
        UI2["停車場平面車位格網圖<br/>(SVG / CSS Grid 即時狀態)"]
        UI3["尖峰時段與使用率圖表<br/>(Chart.js 趨勢分析)"]
        UI4["模擬器控制台 (Demo/Admin)<br/>(湧入測試 / 手動點選佔用 / 倍速)"]
    end

    subgraph Server["後端服務層 (Flask App + Blueprints)"]
        API_Q["查詢 API<br/>/api/lots, /api/spots, /api/analytics"]
        API_S["模擬器控制 API<br/>/api/simulator/*"]
        SSE["即時推播 / 輪詢端點<br/>/api/stream/parking (SSE)"]
        SVC["車位狀態更新服務<br/>(Sensor Event Processor)"]
    end

    subgraph Sim["停車場狀態模擬器 (Simulator Engine)"]
        SIM_LOOP["背景排程器 (Daemon Thread)<br/>定時觸發 tick()"]
        SIM_MODEL["潮汐車流機率模型<br/>(尖峰/離峰/隨機進出/異常事件)"]
    end

    subgraph DB["資料持久化層 (SQLite + WAL)"]
        TBL1["parking_lots (停車場分區)"]
        TBL2["parking_spots (個別車位)"]
        TBL3["parking_event_logs (感測進出紀錄)"]
        TBL4["occupancy_snapshots (時段統計快照)"]
    end

    SIM_LOOP --> SIM_MODEL
    SIM_MODEL -->|"產生虛擬攝影機辨識事件"| SVC
    API_S -->|"手動觸發/修改參數/單步測試"| SIM_MODEL
    API_S -->|"手動切換車位狀態"| SVC
    SVC -->|"批次交易寫入 (WAL)"| DB
    API_Q -->|"查詢即時狀態與歷史統計"| DB
    SSE -->|"推送最新狀態摘要"| Client
    Client <-->|"Fetch JSON / SSE"| Server
```

---

## 3. 資料模型設計 (Database Schema)

資料庫採用 SQLite（存放於 `instance/parking.db`），啟用 `WAL` 模式支援多執行緒讀寫。

### 3.1 `parking_lots`（停車場分區）
| 欄位名稱 | 型別 | 說明 |
| :--- | :--- | :--- |
| `id` | Integer (PK) | 停車場主鍵 |
| `code` | String(20), Unique | 場區代碼（如 `NORTH-A`, `LIB-B1`, `ENG-C`） |
| `name` | String(100), Not Null | 停車場名稱（如「北側綜合停車場」、「圖書館地下停車場」） |
| `zone_type` | String(30) | 區域類型（`outdoor`, `indoor`, `basement`） |
| `campus_area` | String(50) | 校區位置（如「行政區」、「教學區」、「宿舍區」） |
| `total_spots` | Integer, Not Null | 總車位數（由種子資料或格網配置計算） |
| `is_open` | Boolean, Default True | 是否開放停車 |
| `updated_at` | DateTime | 最後狀態更新時間 |

### 3.2 `parking_spots`（個別車位）
| 欄位名稱 | 型別 | 說明 |
| :--- | :--- | :--- |
| `id` | Integer (PK) | 車位主鍵 |
| `lot_id` | Integer (FK -> `parking_lots.id`) | 所屬停車場 |
| `spot_code` | String(20), Not Null | 車位編號（如 `A-01`, `EV-03`，與 `(lot_id, spot_code)` 唯一） |
| `spot_type` | String(20), Default `'regular'` | 車位類型：`regular`（一般）、`accessible`（無障礙）、`ev`（電動車充電）、`faculty`（教職員） |
| `status` | String(20), Default `'available'` | 狀態列舉：`available`、`occupied`、`reserved`、`maintenance` |
| `grid_row` | Integer, Not Null | 平面圖列座標（供前端格網渲染） |
| `grid_col` | Integer, Not Null | 平面圖行座標（供前端格網渲染） |
| `vehicle_tag` | String(32), Nullable | 模擬匿名車輛識別碼（如 `SIM-8F2A`，離場時清空） |
| `confidence` | Float, Default 1.0 | 模擬攝影機辨識信心值（`0.85` ~ `0.99`） |
| `last_changed_at` | DateTime | 最近一次狀態變更時間 |

### 3.3 `parking_event_logs`（模擬攝影機／感測事件紀錄）
| 欄位名稱 | 型別 | 說明 |
| :--- | :--- | :--- |
| `id` | Integer (PK) | 事件主鍵 |
| `spot_id` | Integer (FK -> `parking_spots.id`) | 關聯車位 |
| `lot_id` | Integer (FK -> `parking_lots.id`) | 關聯停車場（冗餘索引加速場區查詢） |
| `prev_status` | String(20) | 變更前狀態 |
| `new_status` | String(20) | 變更後狀態 |
| `source` | String(30) | 事件來源：`simulator`、`manual_override`、`maintenance` |
| `confidence` | Float | 模擬感測信心度 |
| `created_at` | DateTime, Index | 事件發生時間 |

### 3.4 `occupancy_snapshots`（時段佔用率統計快照）
| 欄位名稱 | 型別 | 說明 |
| :--- | :--- | :--- |
| `id` | Integer (PK) | 快照主鍵 |
| `lot_id` | Integer (FK -> `parking_lots.id`) | 關聯停車場 |
| `occupied_count` | Integer | 當時已停放數 |
| `available_count` | Integer | 當時剩餘空位數 |
| `occupancy_rate` | Float | 佔用率（`0.0` ~ `1.0`） |
| `recorded_at` | DateTime, Index | 快照時間（模擬器每 N 次 tick 或定時寫入） |

---

## 4. 停車場狀態模擬器設計 (Simulator Architecture)

模擬器位於 `parking_app/simulator.py`，設計目標為**「行為像真實校園停車場、結構像可替換感測器、測試可完全確定」**。

### 4.1 校園潮汐車流模型 (Time-of-Day Traffic Profile)
根據校園作息定義不同時段的目標佔用率與進出機率（支援傳入自訂 `now` 或模擬虛擬時間）：
- **清晨離峰 (00:00–07:00)**：低使用率（約 10%–20%），極少變動。
- **上午尖峰 (07:30–10:30)**：教職員與學生湧入，進場機率高、出場機率低，目標使用率拉升至 75%–92%。
- **中午換車潮 (11:30–13:30)**：進出頻率雙高，呈現高周轉率。
- **下午平穩期 (13:30–16:30)**：維持中高使用率（約 65%–85%）。
- **傍晚離峰湧出 (17:00–20:00)**：出場機率大幅高於進場，車位快速釋放至 25%–40%。
- **預設情境模式 (Scenario Presets)**：
  - `normal`：依真實／模擬時間潮汐變化
  - `morning_rush`：強制模擬早八尖峰湧入（快速填滿）
  - `evening_exit`：強制模擬放學／下班離場潮
  - `campus_event`：全校大型活動（多場區接近滿位，僅剩少數流動車位）

### 4.2 虛擬攝影機事件輸出契約
每次 `simulator.tick(now=None, max_events=None)` 執行流程：
1. 讀取各場區目前可用車位與已停放車位。
2. 依當前情境模式與各場區目標佔用率，決定本輪產生之「入場（`available -> occupied`）」與「離場（`occupied -> available`）」事件數量。
3. 挑選出異動車位，附帶隨機模擬信心值（如 `0.88–0.99`）與匿名模擬車牌碼（`SIM-XXXX`）。
4. 呼叫共用服務層 `apply_spot_events(events)` 寫入 `parking_spots` 與 `parking_event_logs`（不直接繞過業務規則，例如 `maintenance` 或 `reserved` 車位不會被一般隨機車流覆蓋）。
5. 週期性寫入 `occupancy_snapshots` 供趨勢圖使用。

### 4.3 執行模式與執行緒安全
- **背景模式**：Flask 啟動時建立單一 `threading.Thread(..., daemon=True)`，依設定間隔（預設 `3.0` 秒，可於控制台調整 `1s ~ 10s` 或暫停）呼叫 `tick()`。
- **手動／測試模式**：支援透過 `/api/simulator/tick` 或單元測試直接呼叫 `simulator.tick(rng=random.Random(42))`，無需 `sleep` 即可驗證狀態轉換與事件寫入。
- **防重入鎖**：以 `threading.Lock()` 保護模擬器內部狀態（`running`, `scenario`, `interval`, `virtual_hour`），確保 HTTP 控制端點與背景執行緒不產生競爭條件。

---

## 5. RESTful API 與即時推播規格

### 5.1 公開查詢 API
| 方法 | 路由 | 說明 |
| :--- | :--- | :--- |
| `GET` | `/api/lots` | 取得全校各停車場總覽（總車位、剩餘數、依車位類型統計、壅塞狀態燈號） |
| `GET` | `/api/lots/<lot_code>` | 取得單一停車場詳細資訊與所有車位格網清單（支援 `?type=ev&status=available` 篩選） |
| `GET` | `/api/spots/search` | 跨場區搜尋符合條件的空位（如快速尋找「最近的電動車空位」或「無障礙空位」） |
| `GET` | `/api/events/recent` | 取得近期進出／狀態異動事件紀錄（支援 `?lot_code=...&limit=20`） |
| `GET` | `/api/analytics/occupancy` | 取得各場區歷史使用率時間序列資料（供 Chart.js 繪圖） |

### 5.2 即時更新端點
| 方法 | 路由 | 說明 |
| :--- | :--- | :--- |
| `GET` | `/api/stream/parking` | Server-Sent Events (SSE) 串流，每當有狀態異動或固定週期推送最新場區摘要與異動事件，前端亦可優雅降級為定時輪詢 |

### 5.3 模擬器控制 API（展示／管理專用）
| 方法 | 路由 | 說明 |
| :--- | :--- | :--- |
| `GET` | `/api/simulator/status` | 查詢模擬器目前狀態（是否運行中、間隔秒數、情境模式、累計事件數） |
| `POST` | `/api/simulator/control` | 啟動 (`start`)、暫停 (`pause`)、變更情境 (`scenario`) 或調整更新間隔 (`interval_sec`) |
| `POST` | `/api/simulator/tick` | 手動觸發一次模擬步進（可選指定 `steps` 或 `burst_count`） |
| `PATCH` | `/api/simulator/spots/<int:spot_id>` | 手動覆寫指定車位狀態（`available` / `occupied` / `reserved` / `maintenance`），模擬現場攝影機單點觸發或管理員鎖定車位 |
| `POST` | `/api/simulator/reset` | 重設所有車位至初始狀態或指定佔用率 |

---

## 6. 前端頁面與互動設計

沿用 Bootstrap 5 搭配乾淨的響應式設計（支援手機端在開車／騎車前快速查詢）：

1. **首頁儀表板 (`/`)**：
   - 全校剩餘車位 KPI 卡片（總空位、整體使用率、無障礙／EV 空位數）。
   - 各停車場卡片列表：顯示擁擠燈號（綠：充裕 >30%、黃：偏滿 10%~30%、紅：已滿/緊張 <10%）、各類型剩餘數與即時進度條。
   - 快速篩選列（只看有空位、電動車位、無障礙車位）。
   - 右側／下方附「即時動態跑馬燈」（顯示模擬攝影機剛偵測到的進出場紀錄）。
2. **停車場平面車位頁 (`/lots/<lot_code>`)**：
   - 使用 CSS Grid 依 `grid_row` / `grid_col` 繪製車位平面圖（含車道區隔與類型圖示）。
   - 點擊車位可檢視詳情（車位編號、類型、狀態、模擬信心值、最近異動時間），並提供「模擬器測試模式」開關允許點擊切換佔用／空位。
3. **趨勢分析頁 (`/analytics`)**：
   - 使用 Chart.js 繪製各場區歷史佔用率折線圖與尖峰時段長條圖。
4. **模擬器控制台 (`/simulator`)**：
   - 提供給開發者與展示簡報用的獨立控制面板：啟停按鈕、情境切換（早八尖峰／放學離場／大型活動）、湧入測試按鈕（「模擬 10 台車同時入場」）、即時事件串流檢視器。

---

## 7. 目標專案目錄結構

```text
flask_db/
├── AGENTS.md                   # AI Agent 與開發團隊協作規範
├── PLAN.md                     # 本全端架構規劃書
├── README.md                   # 專案說明與啟動指南
├── requirements.txt            # 專案依賴套件清單
├── app.py                      # 應用程式入口（啟動開發伺服器與背景模擬器）
├── instance/
│   └── parking.db              # SQLite 資料庫（自動建立，啟用 WAL）
├── parking_app/
│   ├── __init__.py             # create_app() 工廠函式與 SQLite WAL 初始化
│   ├── config.py               # 環境設定（Dev / Test Config）
│   ├── models.py               # SQLAlchemy 資料模型定義
│   ├── seed.py                 # 預設校園停車場與車位平面格網種子資料（冪等）
│   ├── services.py             # 車位狀態更新、統計計算與快照共用邏輯
│   ├── simulator.py            # 停車場狀態模擬器引擎與背景 Daemon 管理
│   └── routes/
│       ├── __init__.py
│       ├── api_parking.py      # 公開查詢 API + SSE 串流端點
│       ├── api_simulator.py    # 模擬器控制與手動覆寫 API
│       └── views.py            # 前端 Jinja2 頁面路由
├── static/
│   ├── css/style.css           # 車位平面圖格網、狀態燈號與自訂樣式
│   └── js/
│       ├── dashboard.js        # 首頁即時更新（SSE / Fetch）與篩選
│       ├── lot_map.js          # 平面車位互動與單點狀態更新
│       └── simulator_ui.js     # 模擬器控制台互動邏輯
├── templates/
│   ├── base.html               # 導航列（總覽 / 趨勢 / 模擬器控制台）與共用版型
│   ├── index.html              # 全校停車場儀表板
│   ├── lot_detail.html         # 單一停車場平面圖頁面
│   ├── analytics.html          # 使用率趨勢分析頁面
│   └── simulator.html          # 模擬器控制台頁面
└── tests/
    ├── conftest.py             # Pytest fixtures（in-memory SQLite app & client）
    ├── test_models_seed.py     # 模型與冪等種子資料測試
    ├── test_simulator.py       # 模擬器確定性 tick、潮汐模型與狀態守衛測試
    └── test_api.py             # RESTful API、篩選與模擬器控制端點測試
```

---

## 8. 分階段實作里程碑 (Implementation Roadmap)

### Phase 1：架構重構與資料庫層建置
- 建立 `parking_app/` 套件與 `create_app()` 工廠函式，設定 SQLite WAL 模式與 `busy_timeout`。
- 實作 `models.py`（`ParkingLot`, `ParkingSpot`, `ParkingEventLog`, `OccupancySnapshot`）。
- 建立 `seed.py` 匯入 3–4 個具代表性的校園停車場（如北側綜合停車場、圖書館地下室、工程館平面場、宿舍區機車/汽車共用區），包含平面圖座標與特殊車位類型。

### Phase 2：停車場狀態模擬器核心與控制 API
- 實作 `services.py` 的原子化狀態轉換函式（驗證合法狀態與維護/保留車位保護）。
- 實作 `simulator.py`（潮汐車流模型、隨機種子注入、確定性 `tick()`、背景執行緒控制）。
- 實作 `/api/simulator/*` 控制端點，支援啟停、情境切換、單步觸發與手動切換車位。

### Phase 3：智慧查詢 API 與即時更新機制
- 實作 `/api/lots`、`/api/lots/<lot_code>`、`/api/spots/search`、`/api/events/recent` 與 `/api/analytics/occupancy`。
- 實作 `/api/stream/parking`（SSE）讓前端可即時收到車位異動更新，無須整頁重新整理。

### Phase 4：前端全端整合與視覺化介面
- 升級 `templates/base.html` 與導航列，建立 `index.html`、`lot_detail.html`、`analytics.html`、`simulator.html`。
- 實作前端 `dashboard.js`、`lot_map.js`、`simulator_ui.js` 及車位格網 CSS，完成端到端互動體驗與響應式排版。

### Phase 5：自動化測試與文件完善
- 在 `requirements.txt` 加入 `pytest`，撰寫完整的模型、模擬器與 API 整合測試（無 `sleep` 依賴）。
- 更新 `README.md` 說明新系統架構、啟動步驟、API 規格與模擬器操作方式。

---

## 9. 驗收與品質標準

1. **即時查詢一致性**：任一車位經模擬器或手動切換後，Dashboard 剩餘數、平面圖顏色與近期事件紀錄必須完全一致。
2. **模擬器穩定性**：背景執行緒連續運行下不出現 SQLite `database is locked` 例外，且 `reserved` / `maintenance` 車位不會被隨機進場邏輯誤佔。
3. **確定性可測性**：`pytest` 全數通過，模擬器邏輯可透過固定 `seed` 與指定 `now` 重現相同結果。
4. **可替換性**：模擬器僅透過 `services.py` 寫入事件；將模擬器停用後，僅靠 API（`PATCH /api/simulator/spots/<id>` 或未來真實攝影機 Webhook）仍可完整驅動整個網站運作。
