# 校園機車停車場智慧查詢系統與狀態模擬器

使用 Flask + Flask-SQLAlchemy + SQLite (WAL) + Bootstrap 5 + Chart.js 建置的校園機車停車場智慧查詢網站，內建依校園作息潮汐變化的停車場狀態模擬器。

## 停車場配置

- **研揚大樓 (`yanyang`)**：900 格一般機車位（每排 15 格 × 2 排為一組，共 30 組，網頁以 2 欄 × 15 列長方形呈現）
- **第一宿舍 (`dorm_1`)**：300 格一般機車位（每排 15 格 × 2 排為一組，共 10 組，網頁以 2 欄 × 5 列長方形呈現）
- **車位狀態**：`available`（空位）與 `occupied`（已停）

## 安裝與啟動

```bash
pip install -r requirements.txt
python app.py
```

啟動後請開啟瀏覽器造訪：`http://127.0.0.1:5000`

## 前端頁面路由

- `/`：全校總覽儀表板（即時空位數、壅塞燈號、推薦空位與感測動態）
- `/lots/yanyang`：研揚大樓機車位平面圖
- `/lots/dorm_1`：第一宿舍機車位平面圖
- `/analytics`：使用率趨勢分析（Chart.js）
- `/simulator`：模擬器控制台（暫停／繼續、時間倍速、時段跳轉、尖峰塞爆、清空重置）

## 執行自動化測試

```bash
python -m pytest -v
```
