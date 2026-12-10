"""RESTful 查詢 API、模擬器控制 API 與前端頁面路由測試。"""

from backend.models import ParkingSpot


def test_pages_render_successfully(client):
    for path in ("/", "/lots/yanyang", "/lots/dorm_1", "/analytics", "/simulator"):
        res = client.get(path)
        assert res.status_code == 200


def test_summary_and_lot_spots_api(client):
    res = client.get("/api/parking/summary")
    assert res.status_code == 200
    body = res.get_json()
    assert len(body["data"]) == 2
    assert body["meta"]["total_spots"] == 1200
    assert body["meta"]["total_available"] == 1200

    res_yy = client.get("/api/lots/yanyang")
    assert res_yy.status_code == 200
    yy_body = res_yy.get_json()
    assert yy_body["data"]["zone"]["name"] == "研揚大樓"
    assert yy_body["data"]["zone"]["grid_cols"] == 15
    assert yy_body["data"]["zone"]["layout_columns"] == 2
    assert yy_body["data"]["zone"]["total_groups"] == 30
    assert len(yy_body["data"]["spots"]) == 900

    res_dorm = client.get("/api/lots/dorm_1")
    assert res_dorm.status_code == 200
    dorm_body = res_dorm.get_json()
    assert dorm_body["data"]["zone"]["name"] == "第一宿舍"
    assert dorm_body["data"]["zone"]["total_groups"] == 10
    assert len(dorm_body["data"]["spots"]) == 300


def test_override_spot_only_allows_available_or_occupied(client):
    spot = ParkingSpot.query.filter_by(spot_code="B-001").first()

    bad = client.patch(f"/api/simulator/spots/{spot.id}", json={"status": "maintenance"})
    assert bad.status_code == 400

    ok = client.patch(f"/api/simulator/spots/{spot.id}", json={"status": "occupied", "stay_seconds": 600})
    assert ok.status_code == 200
    assert ok.get_json()["data"]["status"] == "occupied"

    search = client.get("/api/spots/search?zone_id=dorm_1&limit=5")
    assert search.status_code == 200
    codes = [item["spot_code"] for item in search.get_json()["data"]]
    assert "B-001" not in codes
    assert "B-002" in codes


def test_simulator_control_tick_analytics_and_sse(client):
    ctrl = client.post("/api/simulator/control", json={"speed_multiplier": 60, "simulated_time": "08:15"})
    assert ctrl.status_code == 200
    assert ctrl.get_json()["data"]["simulator"]["speed_multiplier"] == 60.0

    tick = client.post("/api/simulator/tick", json={"steps": 5, "real_dt": 10})
    assert tick.status_code == 200
    assert tick.get_json()["data"]["total_arrivals"] > 0

    analytics = client.get("/api/analytics/occupancy")
    assert analytics.status_code == 200
    assert len(analytics.get_json()["data"]) == 2

    sse = client.get("/api/stream/parking?once=true")
    assert sse.status_code == 200
    assert b"event: parking_update" in sse.data
