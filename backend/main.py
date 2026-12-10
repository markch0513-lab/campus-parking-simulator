"""校園機車停車場智慧查詢網站後端入口、頁面路由與 RESTful API。"""

from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import sys
import time

# 支援直接執行 `python backend/main.py` 與模組執行 `python -m backend.main`
if __package__ in (None, ""):
    ROOT_DIR = str(Path(__file__).resolve().parent.parent)
    if ROOT_DIR not in sys.path:
        sys.path.insert(0, ROOT_DIR)
    from backend.config import BASE_DIR, DevConfig, INSTANCE_DIR
    from backend.models import db, ParkingEventLog, ParkingSpot, VALID_SPOT_STATUSES
    from backend.seed import seed_parking_data
    from backend.services import (
        get_occupancy_analytics,
        get_parking_summary,
        get_recent_events,
        get_zone_spots,
        override_spot_status,
        resolve_lot,
        search_available_spots,
    )
    from backend.simulator import ParkingSimulator, simulator as default_simulator
else:
    from .config import BASE_DIR, DevConfig, INSTANCE_DIR
    from .models import db, ParkingEventLog, ParkingSpot, VALID_SPOT_STATUSES
    from .seed import seed_parking_data
    from .services import (
        get_occupancy_analytics,
        get_parking_summary,
        get_recent_events,
        get_zone_spots,
        override_spot_status,
        resolve_lot,
        search_available_spots,
    )
    from .simulator import ParkingSimulator, simulator as default_simulator

from flask import Flask, Response, abort, jsonify, render_template, request, stream_with_context
from sqlalchemy import event


def _configure_sqlite_wal(app: Flask) -> None:
    """為檔案型 SQLite 啟用 WAL 模式與 busy_timeout 以避免並發寫入鎖死。"""
    uri = app.config.get("SQLALCHEMY_DATABASE_URI", "")
    if not uri.startswith("sqlite:///") or uri == "sqlite:///:memory:":
        return

    with app.app_context():
        engine = db.engine

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragmas(dbapi_conn, _connection_record):
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA synchronous=NORMAL;")
            cursor.execute("PRAGMA busy_timeout=5000;")
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.close()


def _should_start_simulator(app: Flask) -> bool:
    """判斷是否應啟動背景模擬器執行緒（避免 Werkzeug reloader 重複啟動）。"""
    if app.config.get("TESTING") or not app.config.get("SIMULATOR_AUTO_START", True):
        return False
    if app.debug:
        return os.environ.get("WERKZEUG_RUN_MAIN") == "true"
    return True


def _parse_simulated_time(raw_value: str, reference: datetime) -> datetime:
    """解析 ISO 日期時間或 HH:MM 字串為虛擬時鐘 datetime。"""
    text = raw_value.strip()
    if len(text) == 5 and ":" in text:
        hour_str, min_str = text.split(":", 1)
        return reference.replace(
            hour=int(hour_str),
            minute=int(min_str),
            second=0,
            microsecond=0,
        )
    return datetime.fromisoformat(text).replace(microsecond=0)


def create_app(
    config_object: object = DevConfig,
    sim_instance: ParkingSimulator | None = None,
) -> Flask:
    """建立並初始化 Flask 應用程式。"""
    app = Flask(
        __name__,
        template_folder=str(BASE_DIR / "templates"),
        static_folder=str(BASE_DIR / "static"),
    )
    app.config.from_object(config_object)
    app.json.ensure_ascii = False

    INSTANCE_DIR.mkdir(parents=True, exist_ok=True)
    db.init_app(app)
    _configure_sqlite_wal(app)

    sim = sim_instance or default_simulator
    sim.attach_app(app)
    app.extensions["parking_simulator"] = sim

    with app.app_context():
        db.create_all()
        seeded = seed_parking_data(now=sim.sim_time)
        if (
            not app.config.get("TESTING")
            and seeded
            and ParkingEventLog.query.count() == 0
            and ParkingSpot.query.filter_by(status="occupied").count() == 0
        ):
            sim.warmup_initial_occupancy()

    if _should_start_simulator(app):
        sim.start_background(app)

    @app.after_request
    def _add_cors_headers(response: Response) -> Response:
        if request.path.startswith("/api/"):
            response.headers.setdefault("Access-Control-Allow-Origin", "*")
            response.headers.setdefault(
                "Access-Control-Allow-Methods", "GET, POST, PATCH, PUT, DELETE, OPTIONS"
            )
            response.headers.setdefault("Access-Control-Allow-Headers", "Content-Type")
        return response

    @app.errorhandler(404)
    def _handle_404(err):
        if request.path.startswith("/api/"):
            return jsonify({"error": "找不到請求的 API 資源"}), 404
        return err

    @app.errorhandler(405)
    def _handle_405(err):
        if request.path.startswith("/api/"):
            return jsonify({"error": "不支援的 HTTP 請求方法"}), 405
        return err

    @app.errorhandler(500)
    def _handle_500(err):
        if request.path.startswith("/api/"):
            return jsonify({"error": "伺服器內部錯誤"}), 500
        return err

    # ==========================================================
    # 前端網頁路由 (Jinja2 Views)
    # ==========================================================

    @app.route("/", methods=["GET"])
    def view_dashboard():
        """全校機車停車場智慧查詢總覽儀表板。"""
        zones, meta = get_parking_summary()
        return render_template("index.html", zones=zones, meta=meta, sim=sim.get_status())

    @app.route("/lots/<zone_id>", methods=["GET"])
    def view_lot_detail(zone_id: str):
        """單一停車場長方形車位格網圖頁面。"""
        lot = resolve_lot(zone_id)
        if lot is None:
            abort(404)
        zones, _ = get_parking_summary()
        return render_template(
            "lot_detail.html",
            zone=lot.to_dict(),
            zones=zones,
            sim=sim.get_status(),
        )

    @app.route("/analytics", methods=["GET"])
    def view_analytics():
        """各區佔用率歷史趨勢分析頁面。"""
        zones, _ = get_parking_summary()
        return render_template("analytics.html", zones=zones, sim=sim.get_status())

    @app.route("/simulator", methods=["GET"])
    def view_simulator():
        """模擬器即時控制台頁面。"""
        zones, meta = get_parking_summary()
        return render_template("simulator.html", zones=zones, meta=meta, sim=sim.get_status())

    # ==========================================================
    # 核心查詢 API
    # ==========================================================

    @app.route("/api/health", methods=["GET"])
    def api_health():
        return jsonify(
            {
                "status": "ok",
                "simulator": sim.get_status(),
            }
        ), 200

    @app.route("/api/parking/summary", methods=["GET"])
    @app.route("/api/lots", methods=["GET"])
    def api_parking_summary():
        """取得各機車停車場總覽與剩餘車位統計。"""
        zones, meta = get_parking_summary()
        meta["simulator"] = sim.get_status()
        return jsonify({"data": zones, "meta": meta}), 200

    @app.route("/api/parking/<zone_id>/spots", methods=["GET"])
    @app.route("/api/lots/<zone_id>", methods=["GET"])
    def api_zone_spots(zone_id: str):
        """取得特定停車場的個別車位狀態陣列。"""
        status_filter = request.args.get("status")

        if status_filter and status_filter not in VALID_SPOT_STATUSES:
            return jsonify({"error": f"無效的車位狀態篩選：{status_filter}"}), 400

        result = get_zone_spots(zone_id, status=status_filter)
        if result is None:
            return jsonify({"error": f"找不到停車場：{zone_id}"}), 404

        sim_status = sim.get_status()
        return jsonify(
            {
                "data": result,
                "meta": {
                    "zone_id": result["zone"]["zone_id"],
                    "count": len(result["spots"]),
                    "simulated_time": sim_status["simulated_time"],
                    "period_label": sim_status["period_label"],
                },
            }
        ), 200

    @app.route("/api/spots/search", methods=["GET"])
    def api_search_spots():
        """跨停車區快速搜尋可用空位。"""
        zone_id = request.args.get("zone_id")
        limit = request.args.get("limit", default=50, type=int)

        spots = search_available_spots(zone_id=zone_id, limit=limit)
        return jsonify({"data": spots, "meta": {"count": len(spots)}}), 200

    @app.route("/api/events/recent", methods=["GET"])
    def api_recent_events():
        """取得近期虛擬攝影機進出事件紀錄。"""
        zone_id = request.args.get("zone_id") or request.args.get("lot_code")
        limit = request.args.get("limit", default=30, type=int)

        events = get_recent_events(zone_id=zone_id, limit=limit)
        return jsonify({"data": events, "meta": {"count": len(events)}}), 200

    @app.route("/api/analytics/occupancy", methods=["GET"])
    def api_analytics_occupancy():
        """取得各停車區佔用率歷史時間序列資料。"""
        zone_id = request.args.get("zone_id") or request.args.get("lot_code")
        limit = request.args.get("limit", default=60, type=int)

        series = get_occupancy_analytics(zone_id=zone_id, limit=limit)
        return jsonify({"data": series, "meta": {"zones": len(series)}}), 200

    # ==========================================================
    # 即時串流端點 (SSE)
    # ==========================================================

    @app.route("/api/stream/parking", methods=["GET"])
    def api_stream_parking():
        """以 Server-Sent Events 推送即時各區總覽與近期異動事件。"""
        once = request.args.get("once", default="false").lower() == "true"

        def _event_stream():
            while True:
                zones, meta = get_parking_summary()
                meta["simulator"] = sim.get_status()
                recent = get_recent_events(limit=10)
                payload = json.dumps(
                    {"summary": zones, "meta": meta, "recent_events": recent},
                    ensure_ascii=False,
                )
                yield f"event: parking_update\ndata: {payload}\n\n"
                if once:
                    break
                time.sleep(2.0)

        return Response(
            stream_with_context(_event_stream()),
            mimetype="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )

    # ==========================================================
    # 模擬器控制 API
    # ==========================================================

    @app.route("/api/simulator/status", methods=["GET"])
    def api_simulator_status():
        """取得目前模擬器狀態。"""
        return jsonify({"data": sim.get_status()}), 200

    @app.route("/api/simulator/control", methods=["POST"])
    def api_simulator_control():
        """控制模擬器：暫停/繼續、調整時間加速倍率、觸發「尖峰塞爆」或「清空重置」。"""
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or not payload:
            return jsonify({"error": "請提供有效的 JSON 控制參數"}), 400

        effects: dict = {}

        try:
            raw_speed = (
                payload.get("speed_multiplier")
                if payload.get("speed_multiplier") is not None
                else payload.get("speed", payload.get("time_scale"))
            )
            if raw_speed is not None:
                sim.set_speed_multiplier(float(raw_speed))
                effects["speed_multiplier"] = sim.speed_multiplier

            if payload.get("tick_interval") is not None:
                sim.set_tick_interval(float(payload["tick_interval"]))
                effects["tick_interval"] = sim.tick_interval

            if payload.get("simulated_time"):
                parsed_time = _parse_simulated_time(str(payload["simulated_time"]), sim.sim_time)
                sim.set_simulated_time(parsed_time)
                effects["simulated_time"] = parsed_time.isoformat(timespec="seconds")

            if "running" in payload:
                sim.set_running(bool(payload["running"]))
            elif "paused" in payload:
                sim.set_running(not bool(payload["paused"]))

            action = str(payload.get("action") or "").strip().lower()
            mode = str(payload.get("mode") or "").strip().lower()
            directive = action or mode

            if directive in ("pause", "stop", "暫停"):
                sim.set_running(False)
                effects["action"] = "paused"
            elif directive in ("resume", "start", "continue", "繼續"):
                sim.set_running(True)
                effects["action"] = "resumed"
            elif directive in ("toggle", "切換"):
                sim.set_running(not sim.running)
                effects["action"] = "resumed" if sim.running else "paused"
            elif directive in ("peak_jam", "rush_peak", "morning_rush", "peak", "尖峰塞爆"):
                jam_result = sim.trigger_peak_jam()
                effects["action"] = "peak_jam"
                effects["filled_spots"] = jam_result["filled_spots"]
            elif directive in ("clear_reset", "reset", "clear", "清空重置"):
                reset_time = payload.get("reset_time", True)
                reset_result = sim.reset_all(reset_time_to_night=bool(reset_time))
                effects["action"] = "clear_reset"
                effects["cleared_spots"] = reset_result["cleared_spots"]
            elif directive in ("normal", "正常"):
                sim.set_mode("normal")
                effects["action"] = "normal"
            elif directive:
                return jsonify({"error": f"不支援的控制指令：{directive}"}), 400

        except (ValueError, TypeError) as exc:
            return jsonify({"error": str(exc)}), 400

        zones, meta = get_parking_summary()
        return jsonify(
            {
                "message": "模擬器控制指令執行成功",
                "data": {
                    "simulator": sim.get_status(),
                    "effects": effects,
                    "summary": zones,
                    "meta": meta,
                },
            }
        ), 200

    @app.route("/api/simulator/tick", methods=["POST"])
    def api_simulator_tick():
        """手動觸發模擬器單步或多步推進（便於展示與測試）。"""
        payload = request.get_json(silent=True) or {}
        steps = int(payload.get("steps", 1))
        if steps < 1 or steps > 120:
            return jsonify({"error": "steps 須介於 1 至 120 之間"}), 400

        real_dt = payload.get("real_dt")
        last_result = None
        total_arrivals = 0
        total_departures = 0

        for _ in range(steps):
            last_result = sim.tick(real_dt=real_dt)
            total_arrivals += last_result["arrivals"]
            total_departures += last_result["departures"]

        return jsonify(
            {
                "message": f"已完成 {steps} 次模擬步進",
                "data": {
                    "steps": steps,
                    "total_arrivals": total_arrivals,
                    "total_departures": total_departures,
                    "last_tick": last_result,
                    "simulator": sim.get_status(),
                },
            }
        ), 200

    @app.route("/api/simulator/spots/<int:spot_id>", methods=["PATCH"])
    def api_simulator_override_spot(spot_id: int):
        """手動覆寫特定車位狀態，模擬單點感測器進出切換。"""
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or "status" not in payload:
            return jsonify({"error": "請提供目標狀態 status"}), 400

        new_status = str(payload["status"]).strip()
        stay_seconds = payload.get("stay_seconds")
        try:
            updated = override_spot_status(
                spot_id=spot_id,
                new_status=new_status,
                stay_seconds=int(stay_seconds) if stay_seconds is not None else None,
                now=sim.sim_time,
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

        if updated is None:
            return jsonify({"error": f"找不到車位 ID：{spot_id}"}), 404

        return jsonify({"message": "車位狀態更新成功", "data": updated}), 200

    @app.route("/api/simulator/reset", methods=["POST"])
    def api_simulator_reset():
        """清空重置所有已停放車位。"""
        result = sim.reset_all(reset_time_to_night=True)
        return jsonify({"message": "已完成清空重置", "data": result}), 200

    return app


if __name__ == "__main__":
    application = create_app()
    application.run(host="127.0.0.1", port=5000, debug=True, use_reloader=False)
