# AGENTS.md — 校園停車場智慧查詢網站開發規範

本文件提供給在此專案中協作的 AI Agent 與開發者，定義專案背景、系統邊界、程式碼慣例與驗證準則。

---

## 1. 專案定位與現況

- **目標系統**：校園停車場智慧查詢網站（Smart Campus Parking Inquiry System），並內建「停車場狀態模擬器（Parking State Simulator）」作為虛擬攝影機／IoT 感測器的後端數據來源。
- **現有基礎（Baseline）**：專案根目錄目前為 Flask + Flask-SQLAlchemy + SQLite + Jinja2 + Bootstrap 5 的簡易範例（原 `app.py` 為部落格 CRUD 範本）。新系統沿用此輕量化全端技術棧，逐步模組化重構（詳細步驟見 `PLAN.md`）。
- **語言慣例**：
  - 程式碼識別字（類別、函式、變數、路由、JSON key）：使用清晰一致的**英文**（`snake_case` / `PascalCase`）。
  - 使用者介面（UI）、API 提示訊息與技術文件：使用**繁體中文（`zh-Hant`）**。

---

## 2. 技術棧與關鍵依賴

- **後端框架**：Python 3.10+、Flask 3.x
- **ORM 與資料庫**：Flask-SQLAlchemy 3.x + SQLite（儲存於 `instance/`）
- **模擬器排程**：Python 標準庫 `threading`（輕量背景 Daemon）搭配可手動觸發的 `tick()` 方法（便於測試與展示）；避免引入過重的外部 Broker（如 Celery/Redis），除非後續明確擴充。
- **即時更新機制**：Server-Sent Events (SSE) 或固定間隔 Fetch 輪詢（不強制導入 WebSocket server）。
- **前端介面**：Jinja2 模板 + Bootstrap 5（CDN）+ 原生 JavaScript（Fetch API / EventSource）+ Chart.js（數據視覺化，視 Phase 4 需求導入）。
- **測試框架**：`pytest`

---

## 3. 核心架構邊界與設計原則

### 3.1 模擬器與業務邏輯分離（重要）
- **模擬器（`simulator/`）只負責產生「虛擬感測事件」**，模擬真實攝影機辨識結果（例如：車位編號、目標狀態 `occupied` / `available`、辨識信心值 `confidence`、事件時間戳）。
- **查詢與業務層（`routes/` / `services/`）不應依賴模擬器的內部實作細節**；前端與查詢 API 只讀取資料庫中的即時狀態與事件紀錄。日後若接上真實攝影機或 MQTT/Webhook，只需替換資料輸入來源即可無痛切換。
- 模擬器必須支援**確定性步進（`step()` / `tick()`）**與**暫停／恢復**，嚴禁將模擬邏輯寫死在無法單元測試的無限迴圈中。

### 3.2 SQLite 並發與寫入安全
由於背景模擬器執行緒與 Flask HTTP 請求執行緒會同時存取 SQLite：
1. 啟動資料庫連線時應啟用 SQLite **WAL 模式**（`PRAGMA journal_mode=WAL;`）並設定適當的 `busy_timeout`，降低 `database is locked` 風險。
2. 背景模擬器每次更新必須在獨立的 `with app.app_context():` 中執行，**單次 tick 批次寫入並儘快 `commit()`**，不可長時間佔用交易鎖。
3. 讀取單筆資料請優先使用 SQLAlchemy 2.x 寫法 `db.session.get(Model, id)`，避免使用已棄用的 `Query.get()`。

### 3.3 資料隱私與模擬規範
- 即便為模擬系統，車牌或進出紀錄應避免產生真實個人資料，事件紀錄以車位狀態、匿名車牌雜湊或模擬編號（如 `SIM-A102`）呈現。
- 車位狀態必須嚴格遵守列舉值：`available`（空位）、`occupied`（已停放）、`reserved`（保留/專用）、`maintenance`（維護中）。

### 3.4 API 與路由設計規範
- 所有 `/api/*` 端點一律回傳標準 JSON 格式與正確 HTTP 狀態碼（`200`, `201`, `400`, `404`, `409`, `500`）。
- 回應結構維持一致（例如：`{"data": ..., "meta": ...}` 或錯誤時 `{"error": "錯誤訊息"}`）。
- 模擬器控制端點（如手動切換車位、調整車流模式、觸發單步模擬）統一置於 `/api/simulator/*` 命名空間下，與公開查詢 API（`/api/lots/*`、`/api/spots/*`）明確區隔。

---

## 4. Agent 開發與修改守則

1. **循序漸進遵循 `PLAN.md`**：開始實作新功能前，先確認目標對應的 Phase 與資料模型設計，保持架構一致。
2. **依賴管理**：新增任何第三方套件（如 `pytest`）必須同步更新 `requirements.txt`。
3. **不破壞可執行性**：每次修改後需確保 `python app.py`（或 Flask CLI）能正常啟動，且資料庫初始化腳本具備冪等性（重複執行不會產生重複種子資料或崩潰）。
4. **測試優先與隔離**：
   - 測試不得污染開發用資料庫（`instance/*.db`），測試必須使用 SQLite in-memory（`sqlite:///:memory:`）或暫存檔。
   - 測試模擬器行為時，應直接呼叫 `simulator.tick(now=...)` 傳入固定時間與亂數種子（`random.Random(seed)`），禁止在測試中使用 `time.sleep()` 等待背景執行緒。
5. **前端效能與 XSS 防護**：使用 Jinja2 內建跳脫或 JS `textContent` 更新 DOM，避免將後端資料直接拼接入 `innerHTML`。

---

## 5. 常用指令（開發驗證參考）

```bash
# 安裝依賴
pip install -r requirements.txt

# 啟動開發伺服器（預設 Port 5000）
python app.py

# 執行自動化測試（Phase 5 建立 tests/ 後使用）
pytest -v
```
