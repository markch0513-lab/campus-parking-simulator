"""停車場狀態模擬器確定性步進與情境測試（無 sleep 依賴）。"""

from datetime import datetime
import random

from backend.models import ParkingEventLog, ParkingSpot
from backend.services import override_spot_status


def test_deterministic_tick_generates_arrivals_and_logs(app, sim):
    sim.set_speed_multiplier(60.0)
    result = sim.tick(
        real_dt=10.0,
        now=datetime(2026, 12, 10, 8, 15, 0),
        rng=random.Random(42),
    )

    assert result["arrivals"] > 0
    assert result["departures"] == 0
    assert ParkingSpot.query.filter_by(status="occupied").count() == result["arrivals"]
    assert ParkingEventLog.query.count() == result["arrivals"]


def test_countdown_expiration_releases_spot(app, sim):
    spot = ParkingSpot.query.filter_by(spot_code="A-001").first()
    override_spot_status(spot.id, "occupied", stay_seconds=50, now=datetime(2026, 12, 10, 17, 30, 0))

    sim.set_speed_multiplier(60.0)
    result = sim.tick(
        real_dt=1.0,
        now=datetime(2026, 12, 10, 17, 31, 0),
        rng=random.Random(7),
    )

    refreshed = ParkingSpot.query.filter_by(spot_code="A-001").first()
    assert refreshed.status == "available"
    assert refreshed.remaining_seconds == 0
    assert refreshed.vehicle_tag is None
    assert result["departures"] >= 1


def test_peak_jam_and_reset_all(app, sim):
    jam_result = sim.trigger_peak_jam(rng=random.Random(99))
    assert jam_result["filled_spots"] >= 1100
    assert ParkingSpot.query.filter_by(status="occupied").count() >= 1100

    reset_result = sim.reset_all(reset_time_to_night=True)
    assert reset_result["cleared_spots"] >= 1100
    assert ParkingSpot.query.filter_by(status="occupied").count() == 0
    assert ParkingSpot.query.filter_by(status="available").count() == 1200
